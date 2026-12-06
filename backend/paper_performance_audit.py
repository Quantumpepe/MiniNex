"""Offline descriptive PAPER sales audit; no DB, prices, execution or fee charges.

Grouping describes the exit decision, not the complete position lifecycle.
Never assign legacy/manual events to today's session settings. An estimated
5% fee scenario is separate from recorded PnL and is not a collected fee.
"""
from decimal import Decimal, InvalidOperation, localcontext

from .strategy_replay import MODES, REPLAY_ASSETS


def summarize_sales(events):
    groups = {(asset, mode): [] for asset in REPLAY_ASSETS
              for mode in (*MODES, "UNATTRIBUTED")}
    rejected = excluded = 0
    for event in events:
        if not isinstance(event, dict) or event.get("real_trade") is not False:
            rejected += 1
            continue
        if event.get("kind") != "PAPER_SELL" or event.get("asset") not in REPLAY_ASSETS:
            excluded += 1
            continue
        raw = event.get("realized_net_profit")
        try:
            if type(raw) not in (int, float, str, Decimal):
                raise ValueError()
            pnl = Decimal(str(raw))
            if not pnl.is_finite() or abs(pnl) >= Decimal("1e15"):
                raise ValueError()
        except (ValueError, InvalidOperation):
            rejected += 1
            continue
        context = event.get("decision_context")
        mode = "UNATTRIBUTED"
        if (isinstance(context, dict) and type(context.get("schema")) is int
                and context["schema"] == 1
                and context.get("scope") == "PAPER_AUTOMATIC_DECISION"
                and context.get("mode") in MODES
                and context.get("horizon") in ("5m", "15m", "1h", "24h")):
            mode = context["mode"]
        groups[event["asset"], mode].append(pnl)
    rows = []
    with localcontext() as ctx:
        ctx.prec = 65
        for (asset, mode), pnls in groups.items():
            net = sum(pnls, Decimal(0))
            fee = sum((max(p, Decimal(0)) * Decimal("0.05") for p in pnls), Decimal(0))
            rows.append({"asset": asset, "exit_mode": mode, "sales": len(pnls),
                         "wins": sum(p > 0 for p in pnls),
                         "losses": sum(p < 0 for p in pnls),
                         "recorded_paper_net": str(net) if pnls else None,
                         "hypothetical_5pct_fee": str(fee) if pnls else None,
                         "hypothetical_after_fee": str(net - fee) if pnls else None})
    return {"scope": "PAPER_RECORDED_SALES_ONLY", "fee_charged": False,
            "strategy_change_supported": False, "live_performance_verified": False,
            "grouping": "EXIT_DECISION_NOT_POSITION_COHORT",
            "rejected_events": rejected, "excluded_events": excluded, "rows": rows}
