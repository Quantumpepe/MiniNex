"""Shared prospective cost decisions for multileg, independently quoted routes.

No signer, fund movement or order creation. A route estimate is not a
promise of execution or a realized return. All USD inputs include the
current settlement rate; quoted output already contains venue friction.
"""
from decimal import Decimal, ROUND_DOWN

from .live_strategy_economics import _number, review_ordinary_live_sell


def review_quoted_route(*, side, mode, report, amount, output, execution_cost_usd,
                        coin_usd, stable_usd, decision, maximum_input=None,
                        reverse_input_usd=None, reverse_cost_usd=None):
    if side not in ("BUY","SELL") or mode not in ("LONG","AUTO","SPOT_SHORT"):
        raise ValueError("Invalid original trading strategy")
    qty=_number(amount,positive=True)
    output=_number(output,positive=True)
    fee=_number(execution_cost_usd)
    coin_rate=_number(coin_usd,positive=True)
    stable_rate=_number(stable_usd,positive=True)
    if side=="SELL":
        if (report.get("historical_costs_verified") is not True
                or _number(report["review_quantity"],positive=True)!=qty):
            return {"allowed":False,"reason":"LIVE_FIFO_COST_UNVERIFIED"}
        acquisition=_number(report["remaining_fifo_acquisition_usd"],positive=True)
        basis=_number(report["remaining_fifo_total_cost_usd"],positive=True)
        loss=(1-coin_rate*qty/acquisition)*100
        bearish=decision.get("m60",0)<=-0.30 and decision.get("m180",0)<=-0.70
        if loss>=6 or (loss>=Decimal("3.5") and bearish):
            return {"allowed":True,"reason":"LIVE_RISK_EMERGENCY_EXIT" if loss>=6 else "LIVE_RISK_TREND_BREAKDOWN"}
        reverse={}
        if mode=="SPOT_SHORT":
            if not (decision.get("m60",0)<0 and decision.get("m180",0)<0):
                return {"allowed":False,"reason":"SPOT_AWAITING_DOWNTREND"}
            if reverse_input_usd is None or reverse_cost_usd is None:
                return {"allowed":False,"reason":"LIVE_REVERSE_COST_UNVERIFIED"}
            reverse={"current_rebuy_cost_usd":reverse_input_usd,
                     "rebuy_execution_cost_usd":reverse_cost_usd,
                     "observed_decline_pct":max(-Decimal(str(decision["m60"])), -Decimal(str(decision["m180"])))}
        result=review_ordinary_live_sell(mode=mode,fifo_cost_usd=basis,
            minimum_proceeds_usd=output*stable_rate,sell_execution_cost_usd=fee,**reverse)
        return {"allowed":result["allow_ordinary_sell"],"reason":result["reason"]}
    cap=_number(maximum_input,positive=True)*stable_rate
    last=None
    if mode=="SPOT_SHORT":
        if report.get("closed_cycle_unverified") or report.get("unmatched_inventory"):
            return {"allowed":False,"reason":"SPOT_REBUY_HISTORY_UNVERIFIED"}
        if _number(report["remaining_fifo_units"])>0:
            return {"allowed":False,"reason":"SPOT_POSITION_ALREADY_OPEN"}
        closes=report["closed_trades"]
        if closes:
            last=closes[-1]
            if last["stable"]!=decision["stable"]:
                return {"allowed":False,"reason":"SPOT_REBUY_SETTLEMENT_CHANGED"}
            cap=min(cap,_number(last["sale_stable_quantity"])*stable_rate,
                    _number(last["sale_proceeds_after_sell_costs_usd"],positive=True))
    cap-=fee
    if cap<=0:
        return {"allowed":False,"reason":"COIN_BUDGET_INCLUDES_NETWORK_COST"}
    if qty*stable_rate>cap:
        resize=(cap/stable_rate).quantize(Decimal("0.000001"),rounding=ROUND_DOWN)
        return {"allowed":False,"reason":"LIVE_BUY_COST_RESIZE","resize":format(resize,"f")} if resize>0 else {"allowed":False,"reason":"COIN_BUDGET_INCLUDES_NETWORK_COST"}
    if last and output<=_number(last["sold_quantity"],positive=True):
        return {"allowed":False,"reason":"SPOT_REBUY_COST_NOT_COVERED"}
    return {"allowed":True,"reason":"LIVE_BUY_COST_REVIEWED"}


def is_protective_exit(report, *, amount, coin_usd, decision):
    """Independently established loss threshold; no reverse quote required."""
    if report.get("historical_costs_verified") is not True:
        return False
    qty=_number(amount,positive=True)
    if _number(report["review_quantity"],positive=True)!=qty:
        return False
    acquisition=_number(report["remaining_fifo_acquisition_usd"],positive=True)
    loss=(1-_number(coin_usd,positive=True)*qty/acquisition)*100
    return loss>=6 or (loss>=Decimal("3.5") and decision.get("m60",0)<=-0.30 and decision.get("m180",0)<=-0.70)
