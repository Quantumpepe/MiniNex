"""Prospective Ethereum token exit review using independently verified FIFO.

Read-only; no wallet signatures or budget reservation. Supports the direct
LINK/QNT/UNI Router02 route. Do not use this for bridge or native cycles.
"""
import asyncio
from decimal import Decimal, ROUND_CEILING
import time

from .eth_router02_live_quote import _rpc, _single_v3_quote, _ALLOWED_FEES, _USD_BPS_SLIPPAGE
from .shared_evm_swap_receipts import _pair
from .live_strategy_economics import position_fifo_costs, review_ordinary_live_sell
from .shared_evm_policy_reference_rates import _price

DIRECT_ASSETS = frozenset(("LINK", "QNT", "UNI"))
WRAPPED_ASSETS = frozenset(("BTC","SOL","XRP","TRX"))
ASSETS = DIRECT_ASSETS | WRAPPED_ASSETS


def _rpc_positive_hex(value):
    if type(value) is not str or not value.startswith("0x"):
        raise ValueError("Missing network estimate")
    number = int(value, 16)
    if not 0 < number < 2**256:
        raise ValueError("Invalid network estimate")
    return number


def _position_basis(report, *, asset, wallet, amount):
    if asset in DIRECT_ASSETS:
        return position_fifo_costs(report,asset=asset,wallet=wallet,quantity=amount)
    if (report.get("mode")!="CANONICAL_FINALIZED_POSITION_ECONOMICS"
            or report.get("asset")!=asset or report.get("family")!="WRAPPED_SPOT"
            or report.get("wallet_address")!=wallet.lower()
            or report.get("historical_costs_verified") is not True
            or Decimal(report["review_quantity"])!=Decimal(amount)):
        raise ValueError("Verified original wrapped position costs unavailable")
    basis=Decimal(report["remaining_fifo_total_cost_usd"])
    if not basis.is_finite() or basis<=0:
        raise ValueError("Invalid original wrapped position basis")
    return Decimal(report["remaining_fifo_acquisition_usd"]),basis


def _minimum_output(prepared, *, asset, stable, side, amount):
    data=prepared["unsigned_transaction"]["data"]
    if asset in WRAPPED_ASSETS:
        from .ethereum_wrapped_spot_policy import decode_wrapped_spot_amounts
        units,minimum=decode_wrapped_spot_amounts(data,asset=asset,stable=stable,
                    side=side,wallet=prepared["wallet_address"])
        pair=_pair(asset,stable,side)
        if Decimal(units).scaleb(-pair["source_decimals"])!=Decimal(amount):
            raise ValueError("Wrapped quote input differs")
        return Decimal(minimum).scaleb(-pair["output_decimals"])
    if not data.startswith("0x04e45aaf") or len(data)!=2+8+7*64:
        raise ValueError("Unsupported exact swap calldata")
    return Decimal(int(data[10+5*64:10+6*64],16)).scaleb(-6 if side=="SELL" else -18)


def review_direct_token_quote(*, report, prepared, asset, stable, amount,
                              rates, now, gas_units, gas_price_wei,
                              mode, decision, rebuy_input_atomic=None, rebuy_gas_units=None):
    if asset not in ASSETS or mode not in ("LONG", "AUTO", "SPOT_SHORT"):
        raise ValueError("Unsupported direct-token exit review")
    if (prepared.get("asset") != asset or prepared.get("side") != "SELL"
            or prepared.get("stable") != stable or prepared.get("input_amount") != amount
            or prepared.get("chain_id") != 1
            or prepared.get("exact_swap_abi_and_amount_verified") is not True
            or prepared.get("wallet_identity_verified") is not True
            or not now < prepared["transaction_expires_at"] <= now+45):
        raise ValueError("Missing current verified SELL quote")
    acquisition,basis = _position_basis(report,asset=asset,wallet=prepared["wallet_address"],amount=amount)
    quantity = Decimal(amount)
    # Risk thresholds use historical acquisition price, not network fees.
    entry = acquisition / quantity
    if not entry.is_finite() or entry <= 0:
        raise ValueError("Invalid verified acquisition price")
    loss_pct = (1 - _price(rates, asset, now)/entry)*100
    bearish = (decision.get("m60", 0) <= -0.30 and decision.get("m180", 0) <= -0.70)
    if loss_pct >= 6 or (loss_pct >= Decimal("3.5") and bearish):
        return {"allow_ordinary_sell": True, "reason": "LIVE_RISK_EMERGENCY_EXIT"
                if loss_pct >= 6 else "LIVE_RISK_TREND_BREAKDOWN",
                "realized": False}
    minimum=_minimum_output(prepared,asset=asset,stable=stable,side="SELL",amount=amount)
    if type(gas_units) is not int or not 0 < gas_units <= 5_000_000:
        raise ValueError("Invalid swap gas estimate")
    if type(gas_price_wei) is not int or not 0 < gas_price_wei < 2**256:
        raise ValueError("Invalid current gas price")
    # Current exact-transaction gas estimate plus a conservative 25% margin.
    # This is a prospective estimate, not a guaranteed final network fee.
    fee = Decimal(gas_units*gas_price_wei).scaleb(-18)*Decimal("1.25")*_price(rates,"ETH",now)
    rebuy={}
    if mode=="SPOT_SHORT":
        if (type(rebuy_input_atomic) is not int or rebuy_input_atomic<=0
                or type(rebuy_gas_units) is not int or not 0<rebuy_gas_units<=5_000_000):
            raise ValueError("Missing executable reverse-route cost estimate")
        if not (decision["m60"]<0 and decision["m180"]<0):
            return {"allow_ordinary_sell":False,"reason":"SPOT_AWAITING_DOWNTREND","realized":False}
        decline=max(-Decimal(str(decision["m60"])), -Decimal(str(decision["m180"])))
        rebuy={"current_rebuy_cost_usd":Decimal(rebuy_input_atomic).scaleb(-6)*_price(rates,stable,now),
               "rebuy_execution_cost_usd":Decimal(rebuy_gas_units*gas_price_wei).scaleb(-18)*Decimal("1.25")*_price(rates,"ETH",now),
               "observed_decline_pct":decline}
    return review_ordinary_live_sell(mode=mode, fifo_cost_usd=basis,
        minimum_proceeds_usd=minimum*_price(rates,stable,now),
        sell_execution_cost_usd=fee, **rebuy)


async def review_direct_token_exit(*, report, prepared, asset, stable, amount,
                                  rates, mode, decision, client, did=None):
    tx=prepared["unsigned_transaction"]
    # Exact transaction, not the Quoter's internal path gas estimate.
    request={k:tx[k] for k in ("from","to","data","value")}
    chain=await _rpc(client,method="eth_chainId",params=[],req_id=921)
    if chain != "0x1":
        raise ValueError("Unexpected gas estimate chain")
    gas=await _rpc(client,method="eth_estimateGas",params=[request],req_id=922)
    price=await _rpc(client,method="eth_gasPrice",params=[],req_id=923)
    # A protective exit must not depend on a hypothetical reverse quote.
    if mode=="SPOT_SHORT":
        risk=review_direct_token_quote(report=report,prepared=prepared,asset=asset,
            stable=stable,amount=amount,rates=rates,now=int(time.time()),
            gas_units=_rpc_positive_hex(gas),gas_price_wei=_rpc_positive_hex(price),
            mode="LONG",decision=decision)
        if risk["reason"] in ("LIVE_RISK_EMERGENCY_EXIT","LIVE_RISK_TREND_BREAKDOWN"):
            return risk
    rebuy={}
    if mode=="SPOT_SHORT":
        # A read-only on-chain reverse quote, no balance/approval required:
        # the proceeds from the prospective sale are not yet in the wallet.
        pair=_pair(asset,stable,"BUY")
        target=int(Decimal(amount).scaleb(pair["output_decimals"]))
        now=int(time.time())
        initial=int((Decimal(amount)*_price(rates,asset,now)/_price(rates,stable,now)
                     *10**6).to_integral_value(rounding=ROUND_CEILING))
        candidate=max(1,initial)
        for _ in range(3):
            if asset in WRAPPED_ASSETS:
                # Exact same immutable wrapped route used by actual orders.
                from .ethereum_wrapped_spot_quote import quote_owner_wrapped_spot
                if not did:
                    raise ValueError("Missing verified owner for reverse route")
                reverse=await quote_owner_wrapped_spot(did,asset=asset,side="BUY",stable=stable,
                    amount=format(Decimal(candidate).scaleb(-6),"f"))
                if reverse.get("wallet_identity_verified") is not True or reverse["transaction"]["from"].lower()!=prepared["wallet_address"].lower():
                    raise ValueError("Reverse quote wallet differs")
                output=int(Decimal(reverse["expected_output_amount"]).scaleb(pair["output_decimals"]))
                # V2 quotes have no gas result. The measured forward swap
                # gas is a conservative proxy with explicit extra overhead,
                # not an independently measured future reverse transaction.
                quote_gas=reverse.get("estimated_swap_gas") or _rpc_positive_hex(gas)
            else:
                options=await asyncio.gather(*(
                    _single_v3_quote(client,pair["source_token"],pair["output_token"],candidate,tier)
                    for tier in _ALLOWED_FEES),return_exceptions=True)
                valid=[x for x in options if type(x) is tuple and x[1]>0]
                if not valid:
                    raise ValueError("Reverse route liquidity unavailable")
                _,output,quote_gas=max(valid,key=lambda x:(x[1],-x[2]))
            guaranteed=output*(10_000-_USD_BPS_SLIPPAGE)//10_000
            if guaranteed>=target:
                # Quoter gas excludes some router overhead; add explicit
                # conservative router/approval allowance, not a real fee.
                rebuy={"rebuy_input_atomic":candidate,
                       "rebuy_gas_units":quote_gas+100_000}
                break
            if guaranteed<=0:
                raise ValueError("Reverse route output unavailable")
            candidate=(candidate*target+guaranteed-1)//guaranteed+1
        if not rebuy:
            raise ValueError("Reverse quote cannot cover sold inventory")
    return review_direct_token_quote(report=report,prepared=prepared,asset=asset,
        stable=stable,amount=amount,rates=rates,now=int(time.time()),
        gas_units=_rpc_positive_hex(gas),gas_price_wei=_rpc_positive_hex(price),
        mode=mode,decision=decision,**rebuy)


async def review_direct_token_rebuy(*, report, prepared, asset, stable,
                                   amount, rates, client, mode="SPOT_SHORT",
                                   maximum_input_amount=None):
    """Verify the exact direct-token BUY, including current network costs.

    SPOT_SHORT reentry additionally uses only the preceding fully closed
    cycle's proceeds and must recover more units. A user can select any
    positive budget; no hard-coded minimum is introduced.
    """
    from .live_strategy_economics import _number
    if (asset not in ASSETS or mode not in ("LONG","AUTO","SPOT_SHORT")
            or prepared.get("asset")!=asset or prepared.get("side")!="BUY"
            or prepared.get("stable")!=stable or prepared.get("input_amount")!=amount
            or prepared.get("chain_id")!=1
            or prepared.get("exact_swap_abi_and_amount_verified") is not True
            or prepared.get("wallet_identity_verified") is not True
            or not int(time.time())<prepared["transaction_expires_at"]<=int(time.time())+45):
        raise ValueError("Missing current verified BUY quote")
    last=None
    if mode=="SPOT_SHORT":
        if (report.get("asset")!=asset
                or report.get("mode")!=("CANONICAL_FINALIZED_POSITION_ECONOMICS" if asset in WRAPPED_ASSETS else "RECONCILED_EVM_FIFO_NET_READ_ONLY")
                or (asset in WRAPPED_ASSETS and report.get("family")!="WRAPPED_SPOT")):
            raise ValueError("Missing verified reentry history")
        if report.get("closed_cycle_unverified"):
            return {"allowed":False,"reason":"SPOT_REBUY_HISTORY_UNVERIFIED"}
        closes=report["closed_trades"]
        remaining=report.get("remaining_fifo_units")
        if remaining is not None and _number(remaining)!=0:
            return {"allowed":False,"reason":"SPOT_POSITION_ALREADY_OPEN"}
        if closes:
            if report.get("wallet_address","").lower()!=prepared["wallet_address"].lower():
                raise ValueError("Original reentry wallet differs")
            last=report.get("last_complete_cycle") if "last_complete_cycle" in report else closes[-1]
            if last is None:
                return {"allowed":False,"reason":"SPOT_REBUY_HISTORY_UNVERIFIED"}
            if last.get("stable")!=stable:
                return {"allowed":False,"reason":"SPOT_REBUY_SETTLEMENT_CHANGED"}
    tx=prepared["unsigned_transaction"]
    minimum=_minimum_output(prepared,asset=asset,stable=stable,side="BUY",amount=amount)
    now=int(time.time())
    stable_rate=_price(rates,stable,now)
    gas=await _rpc(client,method="eth_estimateGas",
        params=[{k:tx[k] for k in ("from","to","data","value")}],req_id=931)
    gas_price=await _rpc(client,method="eth_gasPrice",params=[],req_id=932)
    fee=Decimal(_rpc_positive_hex(gas)*_rpc_positive_hex(gas_price)).scaleb(-18)*Decimal("1.25")*_price(rates,"ETH",int(time.time()))
    cap=None if maximum_input_amount is None else _number(maximum_input_amount,positive=True)*stable_rate
    if last is not None:
        net_sale=Decimal(last["sale_proceeds_after_sell_costs_usd"])
        if not net_sale.is_finite() or net_sale<=0:
            return {"allowed":False,"reason":"SPOT_REBUY_NO_NET_SALE_PROCEEDS"}
        proceeds_cap=min(_number(last["sale_stable_quantity"])*stable_rate,net_sale)
        cap=proceeds_cap if cap is None else min(cap,proceeds_cap)
    if cap is not None:
        cap-=fee
        if cap<=0:
            return {"allowed":False,"reason":"COIN_BUDGET_INCLUDES_NETWORK_COST"}
        if Decimal(amount)*stable_rate>cap:
            from decimal import ROUND_DOWN
            smaller=(cap/stable_rate).quantize(Decimal("0.000001"),rounding=ROUND_DOWN)
            if smaller<=0:
                return {"allowed":False,"reason":"COIN_BUDGET_INCLUDES_NETWORK_COST"}
            return {"allowed":False,"reason":"LIVE_BUY_COST_RESIZE","resize":format(smaller,"f")}
    if last is not None and minimum<=_number(last["sold_quantity"],positive=True):
        return {"allowed":False,"reason":"SPOT_REBUY_COST_NOT_COVERED"}
    return {"allowed":True}
