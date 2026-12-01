"""Current complete cross-EVM route cost preview; no transfers or signatures."""
import asyncio
from decimal import Decimal, ROUND_CEILING
import os
import time

from .ethereum_settlement_plan import settlement_route,CROSS_COIN_CONTRACTS
from .realized_net_accounting import NATIVE_GAS
from .live_position_economics import read_strategy_position_economics
from .live_route_economics import review_quoted_route,is_protective_exit
from .shared_evm_policy_reference_rates import _price,fetch_evm_policy_reference_rates
from .ethereum_settlement_status import _rpc_url
from .shared_evm_swap_receipts import _receipt_rpc
from .live_eth_receipts import _num


async def _gas_price(client,chain):
    url=_rpc_url(chain)
    identity,price=await asyncio.gather(
        _receipt_rpc(client,url,"eth_chainId",[],961),
        _receipt_rpc(client,url,"eth_gasPrice",[],962))
    if _num(identity)!=chain or _num(price)<=0:
        raise ValueError("Current source-chain gas price unavailable")
    return _num(price)


def _cost(leg,rates,now):
    chain=leg["source_chain_id"]
    gas=int(leg["estimated_gas_atomic"])
    bridge=int(leg.get("native_bridge_fee_atomic","0"))
    if gas<=0 or bridge<0:
        raise ValueError("Missing current route cost")
    return (Decimal(gas)*Decimal("1.25")+Decimal(bridge)).scaleb(-18)*_price(rates,NATIVE_GAS[chain],now)


async def _staged_leg(client,record,asset,side,stable,kind,atomic):
    wallet=record["wallet_address"]
    if asset=="AVAX":
        from .ethereum_stargate_staged_execution import prepare_direct_taxi,prepare_staged_swap
        fn=prepare_direct_taxi if kind=="BRIDGE" else prepare_staged_swap
        return await fn(client,side=side,stable=stable,wallet=wallet,
            scope=record["scope"],amount_atomic=atomic,economic_preview=True)
    from .ethereum_across_staged_execution import prepare_staged_across_bridge,prepare_staged_across_local_swap
    fn=prepare_staged_across_bridge if kind=="BRIDGE" else prepare_staged_across_local_swap
    extra={"wallet_id":record["wallet_id"]} if kind=="BRIDGE" else {}
    return await fn(client,asset=asset,side=side,stable=stable,wallet=wallet,
        amount_atomic=atomic,economic_preview=True,**extra)


async def _first_leg(client,record,asset,side,stable,kind,atomic,prepared):
    if prepared is None:
        return await _staged_leg(client,record,asset,side,stable,kind,atomic)
    if "terms" in prepared:
        terms=prepared["terms"]
        plan=prepared["preflight"]
        leg={**plan,"minimum_output_atomic":terms["minimum_output_atomic"],
             "source_chain_id":terms["source_chain_id"]}
        approval=plan.get("manual_approval")
    else:
        leg=dict(prepared)
        approval=prepared.get("approval")
    if approval:
        # An approval-only estimate is not the fee of the later swap/bridge.
        future=await _staged_leg(client,record,asset,side,stable,kind,atomic)
        leg["estimated_gas_atomic"]=str(max(int(leg["estimated_gas_atomic"]),int(future["estimated_gas_atomic"])))
        leg["native_bridge_fee_atomic"]=str(max(int(leg.get("native_bridge_fee_atomic","0")),
                                                int(future.get("native_bridge_fee_atomic","0"))))
    return leg


async def staged_route_quote(*,client,record,asset,side,stable,atomic,rates,prepared=None):
    first,second=("BRIDGE","SWAP") if side=="BUY" else ("SWAP","BRIDGE")
    first_leg=await _first_leg(client,record,asset,side,stable,first,atomic,prepared)
    minimum=int(first_leg["minimum_output_atomic"])
    if minimum<=0:
        raise ValueError("No first-leg output")
    second_leg=await _staged_leg(client,record,asset,side,stable,second,minimum)
    output=Decimal(int(second_leg["minimum_output_atomic"])).scaleb(-18 if side=="BUY" else -6)
    now=int(time.time())
    return output,_cost(first_leg,rates,now)+_cost(second_leg,rates,now)


async def direct_route_quote(*,client,record,asset,side,stable,atomic,rates,prepared=None):
    route=settlement_route(asset,side,stable)
    if prepared is None:
        from .ethereum_settlement_quote import _select_quote
        from .ethereum_settlement_policy_migration import migration_review
        headers={"Accept":"application/json"}
        if os.getenv("MININEX_LIFI_API_KEY","").strip():
            headers["x-lifi-api-key"]=os.environ["MININEX_LIFI_API_KEY"].strip()
        buy=side=="BUY"
        stable_token=route["settlement_contract"]
        coin_token=CROSS_COIN_CONTRACTS[asset]
        _,_,terms,inspected=await _select_quote(client,headers=headers,wallet=record["wallet_address"],
            asset=asset,buy=buy,stable=stable,source_chain=route["source_chain_id"],
            dest_chain=route["destination_chain_id"],
            token_in=stable_token if buy else coin_token,token_out=coin_token if buy else stable_token,
            source_decimals=route["source_decimals"],dest_decimals=route["destination_decimals"],
            units=str(atomic),prefer_direct=True)
        if inspected is None:
            raise ValueError("Reverse bridge route not verified")
        terms={**terms,"unsigned_transaction":inspected["transaction"],"route_sha256":inspected["route_sha256"]}
        if migration_review(terms,record,now=int(time.time()))["migration_kind"]!="EXACT_DIRECT_QUOTE":
            raise ValueError("Reverse bridge route differs from existing permission")
        # No future source inventory exists yet. Use current source gas
        # price and explicit conservative planning allowance for bridge+approval.
        plan={"estimated_gas_atomic":str(620_000*await _gas_price(client,route["source_chain_id"])),
              "native_bridge_fee_atomic":str(inspected["native_bridge_fee_atomic"])}
    else:
        terms,plan=prepared
        plan=dict(plan)
        if plan.get("gas_estimate_kind")=="APPROVAL_ONLY":
            plan["estimated_gas_atomic"]=str(int(plan["estimated_gas_atomic"])+
                620_000*await _gas_price(client,route["source_chain_id"]))
    output=Decimal(int(terms["minimum_output_atomic"])).scaleb(-route["destination_decimals"])
    return output,_cost({**plan,"source_chain_id":route["source_chain_id"]},rates,int(time.time()))


async def review_cross_strategy_route(*,did,client,record,asset,side,stable,atomic,mode,decision,
                                      maximum_input,staged,prepared):
    amount=Decimal(atomic).scaleb(-6 if side=="BUY" else -18)
    rates=await fetch_evm_policy_reference_rates(asset,stable)
    now=int(time.time())
    coin=_price(rates,asset,now)
    rate=_price(rates,stable,now)
    report=None
    if side=="SELL" or mode=="SPOT_SHORT":
        report=await asyncio.to_thread(read_strategy_position_economics,did,
            asset=asset,family="CROSS_EVM",wallet=record["wallet_address"].lower(),
            quantity=format(amount,"f") if side=="SELL" else None)
    if side=="SELL":
        if is_protective_exit(report,amount=amount,coin_usd=coin,decision=decision):
            return {"allowed":True,"reason":"LIVE_RISK_EXIT"}
        if report.get("historical_costs_verified") is not True:
            return {"allowed":False,"reason":"LIVE_FIFO_COST_UNVERIFIED"}
    quote=staged_route_quote if staged else direct_route_quote
    common=dict(client=client,record=record,asset=asset,stable=stable,rates=rates)
    output,fee=await quote(**common,side=side,atomic=atomic,prepared=prepared)
    reverse={}
    if side=="SELL" and mode=="SPOT_SHORT":
        if not (decision.get("m60",0)<0 and decision.get("m180",0)<0):
            return {"allowed":False,"reason":"SPOT_AWAITING_DOWNTREND"}
        candidate=max(1,int((amount*coin/rate*10**6).to_integral_value(rounding=ROUND_CEILING)))
        for _ in range(3):
            bought,reverse_fee=await quote(**common,side="BUY",atomic=candidate)
            if bought>=amount:
                reverse={"reverse_input_usd":Decimal(candidate).scaleb(-6)*rate,
                         "reverse_cost_usd":reverse_fee}
                break
            if bought<=0:
                raise ValueError("Reverse route unavailable")
            candidate=int((Decimal(candidate)*amount/bought).to_integral_value(rounding=ROUND_CEILING))+1
    result=review_quoted_route(side=side,mode=mode,report=report,amount=amount,
        output=output,execution_cost_usd=fee,coin_usd=coin,stable_usd=rate,
        decision={**decision,"stable":stable},maximum_input=maximum_input,**reverse)
    result["estimated_complete_route_cost_usd"]=format(fee,"f")
    return result
