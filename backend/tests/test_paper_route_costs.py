from decimal import Decimal
import pytest
from backend.paper_route_costs import build_estimates, costs_for
from backend.auto_engine import PaperAutoEngine

def test_all_twelve_simulated_route_costs_use_gas_network_and_usd_rates():
    chains=(1,56,137,43114,42161)
    estimates=build_estimates(gas_prices={c:10**9 for c in chains},
        native_usd={1:2000,56:600,137:0.2,43114:20,42161:2000},now=100)
    assert set(estimates)==set("BTC ETH BNB SOL XRP TRX POL AVAX LINK QNT UNI ARB".split())
    assert estimates["ETH"][1].network("ETH")>estimates["LINK"][1].network("LINK")
    assert estimates["XRP"][1].rate>estimates["BTC"][1].rate
    assert estimates["AVAX"][1].network("AVAX")>estimates["POL"][1].network("POL")
    assert all("PAPER ROUTE MODEL" in c.pricing_basis for _,c in estimates.values())
    for asset,(_,costs) in estimates.items():
        engine=PaperAutoEngine(None,costs=costs)
        buy=engine._buy_quote(asset,100,10)
        assert buy and buy["total_spent"]<=100
        assert buy["network_fee"]==costs.network(asset)
        sale=engine._sell_quote(asset,buy["quantity"],10)
        assert sale["net_proceeds"]<buy["total_spent"]

def test_missing_route_network_does_not_get_zero_fee():
    estimates=build_estimates(gas_prices={1:10**9},native_usd={1:2000},now=100)
    assert "AVAX" not in estimates
    assert costs_for("AVAX",now=-1).network("AVAX")>0
