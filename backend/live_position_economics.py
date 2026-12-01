"""Owner-scoped FIFO for prospective trading decisions, from canonical net fills.

This reads the same independently priced persisted fills as realized net
accounting. It does not certify unrelated wallet inventory, generate a
trade, or infer missing historical costs from current prices.
"""
from collections import deque
from decimal import Decimal, localcontext, ROUND_CEILING, ROUND_FLOOR
from fractions import Fraction

from .realized_net_accounting import exact
from .ethereum_settlement_plan import COIN_NETWORKS


def _decimal(value, *, round_up=False):
    with localcontext() as ctx:
        ctx.prec=100
        d=Decimal(value.numerator)/Decimal(value.denominator)
        return format(d.quantize(Decimal("0.000000000000000001"),
                      rounding=ROUND_CEILING if round_up else ROUND_FLOOR),"f")


def position_from_net_fills(rows, *, asset, family, wallet, quantity=None):
    """Build attributable lots, including manual reductions and partial closes."""
    allowed=(COIN_NETWORKS[asset][3], "WRAPPED_SPOT") if asset in ("BTC","SOL","XRP","TRX") else (COIN_NETWORKS[asset][3],)
    if family not in allowed or type(wallet) is not str or not wallet:
        raise ValueError("Invalid original trading inventory family")
    lots=deque()
    last=None
    seen=set()
    unmatched=False
    cycle_sold=cycle_dest=cycle_net=Fraction(0)
    cycle_stable=None
    cycle_verified=True
    for row in rows:
        if (row["asset"],row["family"],row["coin_wallet"])!=(asset,family,wallet):
            continue
        key=row["fill_key"]
        if key in seen or type(row["automatic"]) is not bool:
            raise ValueError("Duplicate or invalid original fill")
        seen.add(key)
        source=exact(row["source_amount"],positive=True)
        dest=exact(row["destination_amount"],positive=True)
        rate=None if row.get("stable_usd") is None else exact(row["stable_usd"],positive=True)
        cost=None if row.get("network_cost_usd") is None else exact(row["network_cost_usd"])
        if row["side"]=="BUY":
            if row["automatic"]:
                if not lots:
                    last=None
                    unmatched=False
                    cycle_sold=cycle_dest=cycle_net=Fraction(0)
                    cycle_stable=None
                    cycle_verified=True
                lots.append([dest,None if rate is None else source*rate,
                             None if rate is None or cost is None else source*rate+cost])
            continue
        if row["side"]!="SELL":
            raise ValueError("Invalid original fill side")
        left=source
        while left and lots:
            lot=lots[0]
            take=min(left,lot[0])
            fraction=take/lot[0]
            for i in (1,2):
                if lot[i] is not None:
                    lot[i]-=lot[i]*fraction
            lot[0]-=take
            left-=take
            if not lot[0]:
                lots.popleft()
        if left:
            unmatched=True
        cycle_sold+=source
        if cycle_stable is None:
            cycle_stable=row["stable"]
        if (not row["automatic"] or unmatched or rate is None or cost is None
                or cycle_stable!=row["stable"]):
            cycle_verified=False
        else:
            cycle_dest+=dest
            cycle_net+=dest*rate-cost
        if not lots:
            last=None
            if cycle_verified and cycle_net>0:
                last={"stable":cycle_stable,"sold_quantity":_decimal(cycle_sold),
                      "sale_stable_quantity":_decimal(cycle_dest),
                      "sale_proceeds_after_sell_costs_usd":_decimal(cycle_net)}
    remaining=sum((lot[0] for lot in lots),Fraction(0))
    chosen=remaining if quantity is None else exact(quantity,positive=True)
    left=chosen
    gross=total=Fraction(0)
    priced=True
    for lot in lots:
        take=min(left,lot[0])
        if take:
            if lot[1] is None or lot[2] is None:
                priced=False
            else:
                gross+=lot[1]*take/lot[0]
                total+=lot[2]*take/lot[0]
            left-=take
        if not left:
            break
    verified=not left and priced and not unmatched
    return {"mode":"CANONICAL_FINALIZED_POSITION_ECONOMICS","asset":asset,"family":family,
            "wallet_address":wallet,"remaining_fifo_units":_decimal(remaining),
            "review_quantity":_decimal(chosen),
            "remaining_fifo_acquisition_usd":_decimal(gross,round_up=True) if verified else None,
            "remaining_fifo_total_cost_usd":_decimal(total,round_up=True) if verified else None,
            "closed_trades":[last] if last else [],"historical_costs_verified":verified,
            "history_seen":bool(seen),"unmatched_inventory":unmatched,
            "closed_cycle_unverified":bool(seen and not remaining and last is None)}


def read_strategy_position_economics(did, *, asset, family, wallet, quantity=None):
    import psycopg
    from psycopg.rows import dict_row
    from .storage import _db_url,_ensure_schema,_safe_did
    from .realized_net_snapshot import NET_FILLS_SQL, hydrate_net_rows
    did=_safe_did(did)
    db=_db_url();_ensure_schema(db)
    with psycopg.connect(db,connect_timeout=6) as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("WITH fills AS ("+NET_FILLS_SQL+") SELECT * FROM fills WHERE asset=%(asset)s ORDER BY settled_at,fill_key",
                        {"did":did,"asset":asset})
            rows=cur.fetchall()
    return position_from_net_fills(hydrate_net_rows(rows),asset=asset,family=family,wallet=wallet,quantity=quantity)
