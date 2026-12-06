import asyncio
from datetime import datetime, timezone
import time

import httpx
import pytest

from backend import alternative_usd_reference as alt
from backend import coingecko_usage as usage
from backend.coingecko_provider import COIN_IDS
from backend.shared_evm_historical_usd import fetch_recent_historical_usd_observation as history


def ticker(asset="ETH", **changes):
    price = "1" if asset in ("USDC", "USDT") else "2000"
    return dict(timestamp=str(int(time.time())), last=price, bid=price, ask=price,
                market=asset+"/USD", market_type="SPOT", **changes)


def market(asset):
    return dict(name=asset+"/USD", base_currency=asset, counter_currency="USD",
                market_type="SPOT", trading="Enabled", matching="Enabled")


@pytest.mark.parametrize("asset", COIN_IDS)
def test_exact_usd_pairs_all_assets_coalesce_and_preserve_provider_timestamp(asset):
    calls = []
    row = ticker(asset)
    def handler(r):
        calls.append(r)
        assert not any("key" in h.lower() for h in r.headers)
        return httpx.Response(200, json=[market(asset)] if r.url.path.endswith("markets/") else [row])
    async def run():
        cache = alt.AlternativeUSDReferences()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            results = await asyncio.gather(*(cache.fetch([asset], c) for _ in range(20)))
        assert results[0][COIN_IDS[asset]]["last_updated_at"] == int(row["timestamp"])
        assert results[0][COIN_IDS[asset]]["reference_provider"] == "BITSTAMP"
        results[0][COIN_IDS[asset]]["usd"] = 0
        assert results[1][COIN_IDS[asset]]["usd"] != 0
    asyncio.run(run())
    assert len(calls) == 2


@pytest.mark.parametrize("field,value", [
    ("last", "NaN"), ("last", True), ("last", "0"), ("ask", "1"),
    ("ask", "9000"), ("timestamp", "0"), ("timestamp", True),
    ("timestamp", str(int(time.time())+900)), ("last", "9999")])
def test_bad_quotes_rejected(field, value):
    row = ticker(); row[field] = value
    with pytest.raises((ValueError, TypeError)):
        alt.quote("ETH", row, "BITSTAMP", int(time.time()))


def test_coinbase_only_exact_enabled_usd_market_and_fresh_trade():
    calls = []
    products = [dict(id="ETH-USD", base_currency="ETH", quote_currency="USD",
                     status="online", trading_disabled=False, cancel_only=False, auction_mode=False)]
    row = dict(price="2000", bid="1999", ask="2001",
               time=datetime.now(timezone.utc).isoformat())
    def handler(r):
        calls.append(str(r.url))
        return httpx.Response(200, json=products if r.url.path == "/products" else row if r.url.path.endswith("/ticker") else [])
    async def run():
        cache = alt.AlternativeUSDReferences()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            result = await cache.fetch(["ETH", "QNT"], c)
        assert result["ethereum"]["reference_provider"] == "COINBASE"
        assert "quant-network" not in result
    asyncio.run(run())
    assert len(calls) == 4


@pytest.mark.parametrize("change", [dict(counter_currency="USDT"), dict(trading="Disabled"),
                                   dict(market_type="PERPETUAL"), dict(name="MATIC/USD")])
def test_never_infers_usd_or_migrated_market(change):
    m = market("POL"); m.update(change)
    def handler(r):
        return httpx.Response(200, json=[m] if r.url.path.endswith("markets/") else [ticker("POL")])
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            assert await alt.AlternativeUSDReferences().fetch(["POL"], c) == {}
    asyncio.run(run())


def test_failed_refresh_does_not_reuse_old_success(monkeypatch):
    tick = [100.0]; monkeypatch.setattr(alt.time, "monotonic", lambda: tick[0])
    fail = [False]
    def handler(r):
        return httpx.Response(503) if fail[0] else httpx.Response(200, json=[market("ETH")] if r.url.path.endswith("markets/") else [ticker()])
    async def run():
        cache = alt.AlternativeUSDReferences()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            assert await cache.fetch(["ETH"], c)
            fail[0] = True; tick[0] += 61
            assert await cache.fetch(["ETH"], c) == {}
            before = cache.requests
            assert await cache.fetch(["ETH"], c) == {}
            assert cache.requests == before
    asyncio.run(run())


@pytest.mark.parametrize("status", [200, 429, 503])
def test_historical_coalescing_failure_cooldown_and_usage(status):
    calls = []
    now = int(time.time()); block = now-600
    def handler(r):
        calls.append(r)
        return httpx.Response(status, json={"prices": [[block*1000, 2000]]})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            results = await asyncio.gather(*(history(asset="ETH", block_unix=block, client=c, now=now)
                                             for _ in range(20)), return_exceptions=True)
            if status == 200:
                assert all(r["usd_price"] == "2000" for r in results)
            else:
                assert all(isinstance(r, Exception) for r in results)
            if status == 429:
                with pytest.raises(Exception):
                    await history(asset="LINK", block_unix=block, client=c, now=now)
    before = usage.snapshot().get("history.attempts", 0)
    asyncio.run(run())
    assert len(calls) == 1
    assert usage.snapshot()["history.attempts"] == before+1


@pytest.mark.parametrize("primary_ok", [True, False])
def test_policy_integration_uses_fallback_only_when_needed(monkeypatch, primary_ok):
    from backend import shared_evm_policy_reference_rates as policy
    now = int(time.time())
    class Primary:
        async def fetch(self):
            if not primary_ok:
                raise ValueError("unavailable")
            return {COIN_IDS[a]: {"usd": "2000" if a == "ETH" else "1", "last_updated_at": now}
                    for a in ("ETH", "USDC")}
    class Backup:
        calls = 0
        async def fetch(self, assets, client=None):
            self.calls += 1
            assert set(assets) == {"ETH", "USDC"}
            return {COIN_IDS[a]: alt.quote(a, ticker(a), "BITSTAMP", now) for a in assets}
    backup = Backup()
    monkeypatch.setattr(policy, "spot_references", Primary())
    monkeypatch.setattr(alt, "alternative_references", backup)
    result = asyncio.run(policy.fetch_evm_policy_reference_rates("ETH", "USDC"))
    assert backup.calls == (0 if primary_ok else 1)
    assert alt.reference_source(result) == ("COINGECKO" if primary_ok else "BITSTAMP")


def test_alternative_provider_honors_longer_retry_after():
    async def run():
        cache = alt.AlternativeUSDReferences()
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: httpx.Response(429, headers={"Retry-After": "900"}))) as c:
            assert await cache.fetch(["ETH"], c) == {}
        assert all(895 < deadline-time.monotonic() <= 900 for deadline in cache._next.values())
    asyncio.run(run())
