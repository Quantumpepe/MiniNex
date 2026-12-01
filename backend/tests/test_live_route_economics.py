from decimal import Decimal
import pytest
from backend.live_route_economics import review_quoted_route

def sell(mode,**overrides):
    args=dict(side="SELL",mode=mode,
        report={"historical_costs_verified":True,"review_quantity":"10",
        "remaining_fifo_acquisition_usd":"100","remaining_fifo_total_cost_usd":"101.5"},
        amount="10",output="99",execution_cost_usd="1.5",coin_usd="9.99",stable_usd="1",
        decision={"m60":-.13,"m180":-.25,"stable":"USDC"},
        reverse_input_usd="100",reverse_cost_usd="1.5")
    args.update(overrides)
    return review_quoted_route(**args)

@pytest.mark.parametrize("asset",["ETH","BNB","POL","AVAX","ARB"])
@pytest.mark.parametrize("mode",["LONG","AUTO","SPOT_SHORT"])
def test_ordinary_small_loss_blocked_for_every_multileg_route(asset,mode):
    assert not sell(mode)["allowed"]

@pytest.mark.parametrize("mode",["LONG","AUTO","SPOT_SHORT"])
def test_protective_exit_does_not_require_reverse_quote(mode):
    assert sell(mode,coin_usd="9.3",reverse_input_usd=None,reverse_cost_usd=None)["allowed"]

def test_spot_short_current_costs_and_previous_proceeds_bound_rebuy():
    report={"remaining_fifo_units":"0","closed_trades":[{"stable":"USDC",
        "sold_quantity":"10","sale_stable_quantity":"98","sale_proceeds_after_sell_costs_usd":"96.5"}]}
    args=dict(side="BUY",mode="SPOT_SHORT",report=report,amount="100",output="10.2",
        execution_cost_usd="1.5",coin_usd="9",stable_usd="1",decision={"stable":"USDC"},
        maximum_input="100")
    assert review_quoted_route(**args)["resize"]=="95.000000"
    args.update(amount="95",output="9.9")
    assert not review_quoted_route(**args)["allowed"]
    args["output"]="10.1"
    assert review_quoted_route(**args)["allowed"]
