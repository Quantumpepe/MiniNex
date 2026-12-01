"""Read-only strategy economics. No signer, order or reservation side effects.

Use conservative minimum settlement proceeds and a fresh execution-cost
estimate, not paper fees, for a prospective LIVE exit. A future fill can
still differ. Missing evidence must not masquerade as a zero fee.
"""
from decimal import Decimal, InvalidOperation, localcontext


def _number(value, *, positive=False):
    if type(value) not in (str, int, Decimal):
        raise ValueError("Exact decimal trade economics required")
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid trade economics") from None
    if (not number.is_finite() or number < 0
            or (positive and number == 0) or number >= Decimal("1e22")):
        raise ValueError("Invalid trade economics")
    return number


def review_ordinary_live_sell(*, mode, fifo_cost_usd, minimum_proceeds_usd,
                              sell_execution_cost_usd,
                              current_rebuy_cost_usd=None, rebuy_execution_cost_usd=None,
                              observed_decline_pct=None):
    """Review an ordinary exit, not a manual exit or independently proved risk exit.

    LONG/AUTO: require a positive projected net result after execution costs.
    SPOT_SHORT: a hypothetical reacquisition of the same units must be cheaper
    than net sale proceeds after applying only an observed decline-sized
    discount to the rebuy cost. This is a scenario, never a price forecast.
    """
    if mode not in ("LONG", "AUTO", "SPOT_SHORT"):
        raise ValueError("Unknown owner strategy")
    with localcontext() as ctx:
        ctx.prec = 65
        basis = _number(fifo_cost_usd, positive=True)
        proceeds = _number(minimum_proceeds_usd, positive=True)
        costs = _number(sell_execution_cost_usd)
        net = proceeds - costs
        profit = net - basis
        if mode == "SPOT_SHORT":
            rebuy = _number(current_rebuy_cost_usd, positive=True)
            drop = _number(observed_decline_pct)
            if drop >= 100:
                raise ValueError("Invalid observed decline")
            # Fixed network costs must not shrink with a hypothetical price.
            rebuy_costs = _number(rebuy_execution_cost_usd)
            hypothetical = rebuy * (1 - drop / 100) + rebuy_costs
            allowed = net > hypothetical and net > 0
            reason = ("SPOT_REBUY_COST_COVERED" if allowed
                      else "SPOT_DOWNTREND_COST_NOT_COVERED")
        else:
            allowed = profit > 0
            reason = ("NET_PROFIT_EXIT" if allowed
                      else "NET_EXIT_NOT_PROFITABLE")
        return {"allow_ordinary_sell": allowed, "reason": reason,
                "projected_net_pnl_usd": format(profit, "f"),
                "minimum_net_proceeds_usd": format(net, "f"),
                "realized": False}


def position_fifo_costs(report, *, asset, wallet, quantity):
    """Allocate exact audited FIFO lots, never a blended average."""
    if (type(report) is not dict
            or report.get("mode") != "RECONCILED_EVM_FIFO_NET_READ_ONLY"
            or report.get("asset") != asset
            or report.get("wallet_address") != wallet
            or report.get("fee_assessed") is not False):
        raise ValueError("Original verified FIFO report required")
    audit = report.get("asset_transfer_audit")
    if (type(audit) is not dict
            or audit.get("external_inventory_reconciled") is not True
            or audit.get("all_asset_movements_match_verified_orders") is not True
            or audit.get("no_other_execution_costs_verified") is not True):
        raise ValueError("Incomplete custody cost evidence")
    held=_number(report.get("remaining_fifo_units"),positive=True)
    requested=_number(quantity,positive=True)
    if requested>held:
        raise ValueError("Unmatched position")
    if requested==held:
        return (_number(report.get("remaining_fifo_acquisition_usd"),positive=True),
                _number(report.get("remaining_fifo_total_cost_usd"),positive=True))
    lots=report.get("remaining_fifo_lots")
    if type(lots) is not list:
        raise ValueError("Partial position needs exact FIFO allocation")
    with localcontext() as ctx:
        ctx.prec=65
        if sum((_number(l["quantity"],positive=True) for l in lots),Decimal(0))!=held:
            raise ValueError("Audited lot quantities differ")
        left=requested
        acquisition=total=Decimal(0)
        for lot in lots:
            units=_number(lot["quantity"],positive=True)
            take=min(left,units)
            acquisition+=_number(lot["acquisition_usd"],positive=True)*take/units
            total+=_number(lot["total_cost_usd"],positive=True)*take/units
            left-=take
            if not left:
                break
        if left or total<acquisition:
            raise ValueError("Unmatched audited FIFO position")
        return acquisition,total


def full_position_fifo_cost(report, *, asset, wallet, quantity):
    # Preserve the original full-position-only helper's contract.
    if _number(report.get("remaining_fifo_units"),positive=True)!=_number(quantity,positive=True):
        raise ValueError("Partial or unmatched position needs exact FIFO allocation")
    if report.get("remaining_fifo_acquisition_usd") is None:
        # Older report/test consumers only requested the total basis.
        report={**report,"remaining_fifo_acquisition_usd":report["remaining_fifo_total_cost_usd"]}
    return position_fifo_costs(report,asset=asset,wallet=wallet,quantity=quantity)[1]
