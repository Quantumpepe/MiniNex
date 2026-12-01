from decimal import Decimal

import pytest

from backend.live_strategy_economics import (
    full_position_fifo_cost, review_ordinary_live_sell,
)


@pytest.mark.parametrize("mode", ["LONG", "AUTO"])
def test_small_positive_price_move_can_still_be_net_loss(mode):
    result = review_ordinary_live_sell(
        mode=mode, fifo_cost_usd="100", minimum_proceeds_usd="101",
        sell_execution_cost_usd="2")
    assert result["allow_ordinary_sell"] is False
    assert Decimal(result["projected_net_pnl_usd"]) == -1
    assert result["realized"] is False


@pytest.mark.parametrize("mode", ["LONG", "AUTO"])
def test_net_positive_sale_allowed(mode):
    result = review_ordinary_live_sell(
        mode=mode, fifo_cost_usd="100", minimum_proceeds_usd="104",
        sell_execution_cost_usd="2")
    assert result["allow_ordinary_sell"] is True
    assert Decimal(result["projected_net_pnl_usd"]) == 2


@pytest.mark.parametrize("drop,allowed", [("0.25", False), ("2", False), ("5", True)])
def test_spot_rebuy_covers_both_network_costs(drop, allowed):
    result = review_ordinary_live_sell(
        mode="SPOT_SHORT", fifo_cost_usd="100", minimum_proceeds_usd="99",
        sell_execution_cost_usd="1.5", current_rebuy_cost_usd="100",
        rebuy_execution_cost_usd="1.5", observed_decline_pct=drop)
    assert result["allow_ordinary_sell"] is allowed


@pytest.mark.parametrize("cost", [None, "-1", "NaN", "Infinity", True, 1.5])
def test_unknown_or_invalid_execution_cost_is_not_zero(cost):
    with pytest.raises(ValueError):
        review_ordinary_live_sell(
            mode="LONG", fifo_cost_usd="100", minimum_proceeds_usd="104",
            sell_execution_cost_usd=cost)


def test_verified_full_position_basis():
    report = {
        "mode": "RECONCILED_EVM_FIFO_NET_READ_ONLY",
        "asset": "LINK", "wallet_address": "wallet", "fee_assessed": False,
        "remaining_fifo_units": "10", "remaining_fifo_total_cost_usd": "101.50",
        "asset_transfer_audit": {
            "external_inventory_reconciled": True,
            "all_asset_movements_match_verified_orders": True,
            "no_other_execution_costs_verified": True,
        },
    }
    assert full_position_fifo_cost(report, asset="LINK", wallet="wallet",
                                   quantity="10") == Decimal("101.50")
    with pytest.raises(ValueError):
        full_position_fifo_cost(report, asset="LINK", wallet="wallet", quantity="5")
    report["asset_transfer_audit"]["external_inventory_reconciled"] = False
    with pytest.raises(ValueError):
        full_position_fifo_cost(report, asset="LINK", wallet="wallet", quantity="10")


def test_partial_position_basis_is_fifo_not_average():
    from backend.live_strategy_economics import position_fifo_costs
    report={"mode":"RECONCILED_EVM_FIFO_NET_READ_ONLY","asset":"LINK",
        "wallet_address":"wallet","fee_assessed":False,
        "remaining_fifo_units":"10","remaining_fifo_acquisition_usd":"150",
        "remaining_fifo_total_cost_usd":"153",
        "remaining_fifo_lots":[{"quantity":"5","acquisition_usd":"50","total_cost_usd":"51"},
            {"quantity":"5","acquisition_usd":"100","total_cost_usd":"102"}],
        "asset_transfer_audit":{"external_inventory_reconciled":True,
          "all_asset_movements_match_verified_orders":True,"no_other_execution_costs_verified":True}}
    assert position_fifo_costs(report,asset="LINK",wallet="wallet",quantity="5")==(
        Decimal("50"),Decimal("51"))
