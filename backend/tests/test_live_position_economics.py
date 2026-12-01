from decimal import Decimal

import pytest

from backend.live_position_economics import position_from_net_fills


def fill(key, side, source, dest, *, asset="BTC", family="WRAPPED_SPOT",
         wallet="wallet", cost="1", rate="1", automatic=True):
    return {"asset":asset,"family":family,"coin_wallet":wallet,"fill_key":key,
            "side":side,"source_amount":source,"destination_amount":dest,
            "stable":"USDC","stable_usd":rate,"network_cost_usd":cost,
            "automatic":automatic}


def report(rows, quantity=None):
    return position_from_net_fills(rows,asset="BTC",family="WRAPPED_SPOT",
                                   wallet="wallet",quantity=quantity)


def test_canonical_partial_fifo_uses_exact_attributed_entry_cost():
    rows=[fill("a","BUY","100","1"),fill("b","BUY","200","1"),
          fill("c","SELL","0.5","60")]
    result=report(rows,"1")
    assert result["historical_costs_verified"]
    assert Decimal(result["remaining_fifo_units"])==Decimal("1.5")
    assert Decimal(result["remaining_fifo_total_cost_usd"])==151


def test_canonical_closed_cycle_aggregates_actual_sell_proceeds_and_costs():
    rows=[fill("a","BUY","100","1"),fill("b","SELL","0.5","55"),
          fill("c","SELL","0.5","56")]
    result=report(rows)
    assert Decimal(result["remaining_fifo_units"])==0
    close=result["closed_trades"][0]
    assert Decimal(close["sold_quantity"])==1
    assert Decimal(close["sale_proceeds_after_sell_costs_usd"])==109


@pytest.mark.parametrize("cost,automatic",[(None,True),("1",False)])
def test_unpriced_or_manual_close_is_not_verified_reentry_capital(cost,automatic):
    result=report([fill("a","BUY","100","1"),fill("b","SELL","1","110",cost=cost,automatic=automatic)])
    assert result["closed_trades"]==[]
    assert result["closed_cycle_unverified"]


def test_unknown_buy_cost_cannot_produce_zero_cost_position():
    result=report([fill("a","BUY","100","1",cost=None)],"1")
    assert not result["historical_costs_verified"]
    assert result["remaining_fifo_total_cost_usd"] is None


def test_other_wallet_and_native_family_do_not_fund_wrapped_cycle():
    result=report([fill("a","BUY","100","1",wallet="other"),
                   fill("b","BUY","100","1",family="NATIVE")],"1")
    assert not result["historical_costs_verified"]
    assert Decimal(result["remaining_fifo_units"])==0
