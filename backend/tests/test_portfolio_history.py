from decimal import Decimal
from backend.portfolio_history import portfolio_observation, _loses_coverage, ASSETS


def _row(value):
    return {"status": "verified", "balance": str(value)}


def _sources():
    core = {"mode": "VERIFIED_READ_ONLY", "wallet_ownership_verified": True,
            "balances": {a: _row(0) for a in ("BTC", "ETH", "USDC", "USDT")}}
    evm = {"mode": "REAL_MAINNET_BALANCES_READ_ONLY", "wallet_ownership_verified": True,
           "assets": {a: _row(0) for a in ("BNB", "POL", "AVAX", "LINK", "QNT", "UNI", "ARB")},
           "wrapped_assets": {a: _row(0) for a in ("WETH", "WBNB", "WPOL", "WAVAX")}}
    native = {"mode": "NATIVE_MAINNET_BALANCES_READ_ONLY", "wallet_ownership_verified": True,
              "assets": {a: _row(0) for a in ("SOL", "XRP", "TRX")}}
    return core, evm, native


def test_read_only_portfolio_counts_native_and_wrapped_once():
    core, evm, native = _sources()
    core["balances"]["USDC"] = _row(2)
    core["balances"]["USDT"] = _row(3)
    evm["assets"]["POL"] = _row(10)
    evm["wrapped_assets"]["WPOL"] = _row(20)
    native["assets"]["XRP"] = _row(7)
    markets = {"POL": {"price_usdt": "0.1", "market_data_valid": True},
               "XRP": {"price_usdt": "1", "market_data_valid": True}}
    amount, coverage = portfolio_observation(core, evm, native, markets)
    assert amount == Decimal("15.00")
    assert len(coverage.split("|")) == len(ASSETS)
    native["assets"]["XRP"] = {"status": "unavailable", "balance": None}
    _, degraded = portfolio_observation(core, evm, native, markets)
    assert _loses_coverage(coverage, degraded)
    assert not _loses_coverage(degraded, coverage)


def test_unknown_balances_not_zero_and_no_unverified_wallet():
    core, evm, native = _sources()
    core["balances"]["USDC"] = {"status": "unavailable", "balance": None}
    assert portfolio_observation(core, evm, native, {}) is None
    core["wallet_ownership_verified"] = False
    assert portfolio_observation(core, evm, native, {}) is None
