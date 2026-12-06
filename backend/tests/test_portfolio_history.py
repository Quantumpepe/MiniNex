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
    assert portfolio_observation(core, evm, native, markets) is None
    assert _loses_coverage(coverage, coverage.replace("XRP:full", "XRP:unknown"))
    assert not _loses_coverage(coverage.replace("XRP:full", "XRP:unknown"), coverage)


def test_unknown_balances_not_zero_and_no_unverified_wallet():
    core, evm, native = _sources()
    core["balances"]["USDC"] = {"status": "unavailable", "balance": None}
    assert portfolio_observation(core, evm, native, {}) is None
    core["wallet_ownership_verified"] = False
    assert portfolio_observation(core, evm, native, {}) is None


import asyncio
from types import SimpleNamespace
import pytest
from backend import portfolio_history as history


def test_snapshot_persists_before_return_and_does_not_invent_failed_values(monkeypatch):
    core, evm, native = _sources()
    async def c(did):return core
    async def e(did):return evm
    async def n(did):return native
    monkeypatch.setattr(history,"get_wallet_balances",c)
    monkeypatch.setattr(history,"get_multicoin_evm_balances",e)
    monkeypatch.setattr(history,"get_native_balances",n)
    saved=[]
    def save(did,at,observation):
        saved.append((did,observation))
        return {"at":at,"value":float(observation[0]),"coverage":observation[1]}
    monkeypatch.setattr(history,"_save",save)
    market=SimpleNamespace(snapshot=lambda:{"markets":{}})
    extra=SimpleNamespace(snapshot=lambda:{})
    result=asyncio.run(history.capture_portfolio_snapshot("did:privy:alice",market,extra))
    assert result["history_saved"] is True and result["point"]["value"]==0
    assert saved[0][0]=="did:privy:alice"
    native["assets"]["XRP"]={"status":"unavailable"}
    result=asyncio.run(history.capture_portfolio_snapshot("did:privy:alice",market,extra))
    assert result["history_saved"] is False and result["point"] is None
    assert len(saved)==1
    native["assets"]["XRP"]=_row(0)
    def fail(*args):raise RuntimeError("private failure")
    monkeypatch.setattr(history,"_save",fail)
    result=asyncio.run(history.capture_portfolio_snapshot("did:privy:alice",market,extra))
    assert result["history_saved"] is False and result["sources"]["core"]==core
    assert "private failure" not in str(result)


def test_snapshot_requires_owner_authentication(monkeypatch):
    from backend import app as api
    from fastapi import HTTPException
    from fastapi.testclient import TestClient
    def reject(auth):raise HTTPException(401,"Login required")
    monkeypatch.setattr(api,"verify_privy_bearer",reject)
    assert TestClient(api.app).get("/api/portfolio/snapshot").status_code==401


@pytest.mark.parametrize("kwargs",[{"limit":0},{"limit":2501},{"after_ms":-1},{"before_ms":0}])
def test_invalid_history_cursor_rejected_without_database(kwargs):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        history.read_portfolio_history("did:privy:alice",**kwargs)
    assert error.value.status_code==422
