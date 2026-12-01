"""Prospective Ethereum token exit review using independently verified FIFO.

Read-only; no wallet signatures or budget reservation. Supports the direct
LINK/QNT/UNI Router02 route. Do not use this for bridge or native cycles.
"""
from decimal import Decimal
import time

from .eth_router02_live_quote import _rpc
from .live_strategy_economics import full_position_fifo_cost, review_ordinary_live_sell
from .shared_evm_policy_reference_rates import _price

ASSETS = frozenset(("LINK", "QNT", "UNI"))


def _rpc_positive_hex(value):
    if type(value) is not str or not value.startswith("0x"):
        raise ValueError("Missing network estimate")
    number = int(value, 16)
    if not 0 < number < 2**256:
        raise ValueError("Invalid network estimate")
    return number


def review_direct_token_quote(*, report, prepared, asset, stable, amount,
                              rates, now, gas_units, gas_price_wei,
                              mode, decision):
    if asset not in ASSETS or mode not in ("LONG", "AUTO"):
        raise ValueError("Unsupported direct-token exit review")
    if (prepared.get("asset") != asset or prepared.get("side") != "SELL"
            or prepared.get("stable") != stable or prepared.get("input_amount") != amount
            or prepared.get("chain_id") != 1
            or prepared.get("exact_swap_abi_and_amount_verified") is not True
            or prepared.get("wallet_identity_verified") is not True
            or not now < prepared["transaction_expires_at"] <= now+45):
        raise ValueError("Missing current verified SELL quote")
    basis = full_position_fifo_cost(report, asset=asset,
        wallet=prepared["wallet_address"], quantity=amount)
    quantity = Decimal(amount)
    # Risk thresholds use historical acquisition price, not network fees.
    entry = Decimal(report["remaining_fifo_acquisition_usd"]) / quantity
    if not entry.is_finite() or entry <= 0:
        raise ValueError("Invalid verified acquisition price")
    loss_pct = (1 - _price(rates, asset, now)/entry)*100
    bearish = (decision.get("m60", 0) <= -0.30 and decision.get("m180", 0) <= -0.70)
    if loss_pct >= 6 or (loss_pct >= Decimal("3.5") and bearish):
        return {"allow_ordinary_sell": True, "reason": "LIVE_RISK_EMERGENCY_EXIT"
                if loss_pct >= 6 else "LIVE_RISK_TREND_BREAKDOWN",
                "realized": False}
    data = prepared["unsigned_transaction"]["data"]
    if not data.startswith("0x04e45aaf") or len(data) != 2+8+7*64:
        raise ValueError("Unsupported exact SELL calldata")
    minimum = Decimal(int(data[10+5*64:10+6*64],16)).scaleb(-6)
    if type(gas_units) is not int or not 0 < gas_units <= 5_000_000:
        raise ValueError("Invalid swap gas estimate")
    if type(gas_price_wei) is not int or not 0 < gas_price_wei < 2**256:
        raise ValueError("Invalid current gas price")
    # Current exact-transaction gas estimate plus a conservative 25% margin.
    # This is a prospective estimate, not a guaranteed final network fee.
    fee = Decimal(gas_units*gas_price_wei).scaleb(-18)*Decimal("1.25")*_price(rates,"ETH",now)
    return review_ordinary_live_sell(mode=mode, fifo_cost_usd=basis,
        minimum_proceeds_usd=minimum*_price(rates,stable,now),
        sell_execution_cost_usd=fee)


async def review_direct_token_exit(*, report, prepared, asset, stable, amount,
                                  rates, mode, decision, client):
    tx=prepared["unsigned_transaction"]
    # Exact transaction, not the Quoter's internal path gas estimate.
    request={k:tx[k] for k in ("from","to","data","value")}
    chain=await _rpc(client,method="eth_chainId",params=[],req_id=921)
    if chain != "0x1":
        raise ValueError("Unexpected gas estimate chain")
    gas=await _rpc(client,method="eth_estimateGas",params=[request],req_id=922)
    price=await _rpc(client,method="eth_gasPrice",params=[],req_id=923)
    return review_direct_token_quote(report=report,prepared=prepared,asset=asset,
        stable=stable,amount=amount,rates=rates,now=int(time.time()),
        gas_units=_rpc_positive_hex(gas),gas_price_wei=_rpc_positive_hex(price),
        mode=mode,decision=decision)
