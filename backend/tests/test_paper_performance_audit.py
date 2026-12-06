import copy
from decimal import Decimal

import pytest

from backend.paper_performance_audit import summarize_sales
from backend import shared_coin_strategy as shared
from backend.auto_engine import PaperAutoEngine, PaperPortfolio


def sale(pnl, **extra):
    return dict(asset="BTC", kind="PAPER_SELL", real_trade=False,
                realized_net_profit=pnl, **extra)


def test_loss_not_offset_against_profitable_trade_fee_and_input_unchanged():
    events = [sale("10"), sale("-20"), sale("0")]
    before = copy.deepcopy(events)
    r = summarize_sales(events)
    row = next(r for r in r["rows"] if r["asset"] == "BTC" and r["exit_mode"] == "UNATTRIBUTED")
    assert Decimal(row["recorded_paper_net"]) == -10
    assert Decimal(row["hypothetical_5pct_fee"]) == Decimal("0.5")
    assert Decimal(row["hypothetical_after_fee"]) == Decimal("-10.5")
    assert row["wins"] == row["losses"] == 1
    assert events == before
    assert r["fee_charged"] is r["strategy_change_supported"] is False
    assert len([x for x in r["rows"] if x["exit_mode"] != "UNATTRIBUTED"]) == 36
    assert all(x["recorded_paper_net"] is None for x in r["rows"] if not x["sales"])


@pytest.mark.parametrize("bad", [None, True, "NaN", "Infinity", "1e15", {}, []])
def test_invalid_pnl_never_becomes_zero(bad):
    r = summarize_sales([sale(bad)])
    assert r["rejected_events"] == 1
    assert sum(x["sales"] for x in r["rows"]) == 0


def test_live_manual_and_legacy_do_not_get_current_mode():
    live = sale(12); live["real_trade"] = True
    legacy = sale(3, strategy_mode="LONG")
    context = {"schema": 1, "scope": "PAPER_AUTOMATIC_DECISION", "mode": "AUTO", "horizon": "15m"}
    r = summarize_sales([live, legacy, sale(4, decision_context=context)])
    assert r["rejected_events"] == 1
    assert next(x for x in r["rows"] if x["asset"] == "BTC" and x["exit_mode"] == "LONG")["sales"] == 0
    assert next(x for x in r["rows"] if x["asset"] == "BTC" and x["exit_mode"] == "AUTO")["sales"] == 1


@pytest.mark.parametrize("asset", shared.COINS)
@pytest.mark.parametrize("mode", ["LONG", "SPOT_SHORT", "AUTO"])
def test_new_automatic_trade_persists_exact_decision_context(monkeypatch, asset, mode):
    def sell(self, asset, feed, at):
        p = self.portfolios[asset]
        self._paper_sell(p, self._sell_quote(asset, p.coin_quantity, 200), at, 200, "TEST")
    class Market:
        def snapshot(self, **kwargs):
            return {"markets": {asset: {}}}
    monkeypatch.setattr(PaperAutoEngine, "process_asset", sell)
    monkeypatch.setenv("RENDER_GIT_COMMIT", "a" * 40)
    p = PaperPortfolio(asset=asset, settlement="USDC", strategy_mode=mode,
                       coin_quantity=1, cost_basis=100)
    decision = shared.evaluate_coin_strategy(asset, p, Market(), 1000.0, "1h")
    context = decision.new_paper_trade["decision_context"]
    assert context == p.trade_history[-1]["decision_context"]
    assert context["mode"] == mode and context["horizon"] == "1h"
    assert context["rules"]["cooldown_seconds"] == 90
    assert context["rules"]["max_additions"] == 3
    assert context["rules"]["price_window_seconds"] == 3600
    assert context["costs"]["pricing_basis"]
    assert context["build_commit"] == "a" * 40
    p.strategy_mode = "LONG" if mode != "LONG" else "AUTO"
    assert context["mode"] == mode
    assert decision.new_paper_trade["real_trade"] is False
