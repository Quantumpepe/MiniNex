"""Prospective native ETH cycle review before the first on-chain leg.

The reverse quote and future conversion gas are estimates; all executed
transactions still use the original exact preflight and consent path.
"""
import asyncio
from decimal import Decimal, ROUND_CEILING
import time

from .eth_router02_live_quote import _rpc, _single_v3_quote, _ALLOWED_FEES, _USD_BPS_SLIPPAGE
from .shared_evm_swap_receipts import _pair
from .shared_evm_policy_reference_rates import _price, fetch_evm_policy_reference_rates
from .live_position_economics import read_strategy_position_economics
from .live_route_economics import review_quoted_route, is_protective_exit
from .live_direct_token_exit_review import _rpc_positive_hex
from .shared_evm_native_sell_deposit import estimate_native_sell_fee_reserve


async def _eth_quote(client,side,stable,atomic):
    pair=_pair("ETH",stable,side)
    options=await asyncio.gather(*(
        _single_v3_quote(client,pair["source_token"],pair["output_token"],atomic,tier)
        for tier in _ALLOWED_FEES),return_exceptions=True)
    valid=[v for v in options if type(v) is tuple and v[1]>0]
    if not valid:
        raise ValueError("Current ETH route quote unavailable")
    _,output,gas=max(valid,key=lambda x:(x[1],-x[2]))
    return max(1,output*(10_000-_USD_BPS_SLIPPAGE)//10_000),gas


async def review_eth_native_sell(*, did,stable,amount_wei,evidence,mode,decision,client):
    amount=Decimal(amount_wei).scaleb(-18)
    report=await asyncio.to_thread(read_strategy_position_economics,
        did,asset="ETH",family="ETHEREUM",wallet=evidence["wallet_address"].lower(),
        quantity=format(amount,"f"))
    rates=await fetch_evm_policy_reference_rates("ETH",stable)
    now=int(time.time())
    coin_rate=_price(rates,"ETH",now)
    stable_rate=_price(rates,stable,now)
    if is_protective_exit(report,amount=amount,coin_usd=coin_rate,decision=decision):
        return {"allowed":True,"reason":"LIVE_RISK_EXIT"}
    if report.get("historical_costs_verified") is not True:
        return {"allowed":False,"reason":"LIVE_FIFO_COST_UNVERIFIED"}
    if await _rpc(client,method="eth_chainId",params=[],req_id=941)!="0x1":
        raise ValueError("Unexpected ETH gas chain")
    gas_atomic=await estimate_native_sell_fee_reserve(
        asset="ETH",stable=stable,source_evidence=evidence,client=client)
    minimum,_=await _eth_quote(client,"SELL",stable,amount_wei)
    reverse={}
    if mode=="SPOT_SHORT":
        if not (decision.get("m60",0)<0 and decision.get("m180",0)<0):
            return {"allowed":False,"reason":"SPOT_AWAITING_DOWNTREND"}
        gas_price=_rpc_positive_hex(await _rpc(client,method="eth_gasPrice",params=[],req_id=942))
        candidate=max(1,int((amount*coin_rate/stable_rate*10**6).to_integral_value(rounding=ROUND_CEILING)))
        for _ in range(3):
            out,gas=await _eth_quote(client,"BUY",stable,candidate)
            if out>=amount_wei:
                reverse={"reverse_input_usd":Decimal(candidate).scaleb(-6)*stable_rate,
                         "reverse_cost_usd":Decimal((gas+160_000)*gas_price).scaleb(-18)*coin_rate*Decimal("1.25")}
                break
            candidate=(candidate*amount_wei+out-1)//out+1
    # Existing reserve uses measured deposit gas and current gas price
    # with a planning allowance for the later swap. Not a realized fee.
    return review_quoted_route(side="SELL",mode=mode,report=report,amount=amount,
        output=Decimal(minimum).scaleb(-6),execution_cost_usd=Decimal(gas_atomic).scaleb(-18)*coin_rate*Decimal("1.25"),
        coin_usd=coin_rate,stable_usd=stable_rate,decision={**decision,"stable":stable},**reverse)


async def review_eth_native_buy(*, report,prepared,stable,amount,rates,mode,decision,maximum_input,client):
    tx=prepared["unsigned_transaction"]
    data=tx["data"]
    if (prepared.get("asset")!="ETH" or prepared.get("side")!="BUY"
            or prepared.get("stable")!=stable or prepared.get("input_amount")!=amount
            or not data.startswith("0x04e45aaf") or len(data)!=2+8+7*64):
        raise ValueError("Unexpected verified ETH BUY")
    minimum=Decimal(int(data[10+5*64:10+6*64],16)).scaleb(-18)
    if await _rpc(client,method="eth_chainId",params=[],req_id=943)!="0x1":
        raise ValueError("Unexpected ETH gas chain")
    gas=_rpc_positive_hex(await _rpc(client,method="eth_estimateGas",
        params=[{k:tx[k] for k in ("from","to","data","value")}],req_id=944))
    gas_price=_rpc_positive_hex(await _rpc(client,method="eth_gasPrice",params=[],req_id=945))
    now=int(time.time())
    coin_rate=_price(rates,"ETH",now)
    # Later WETH withdrawal is not yet executable; explicitly reserve an
    # additional 60k gas planning allowance at the current network rate.
    fee=Decimal((gas+60_000)*gas_price).scaleb(-18)*coin_rate*Decimal("1.25")
    return review_quoted_route(side="BUY",mode=mode,report=report,amount=amount,
        output=minimum,execution_cost_usd=fee,coin_usd=coin_rate,
        stable_usd=_price(rates,stable,now),decision={**decision,"stable":stable},maximum_input=maximum_input)
