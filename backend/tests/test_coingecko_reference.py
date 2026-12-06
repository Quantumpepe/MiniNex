"""No live HTTP: concurrent consumers, provider failures and strict LIVE freshness."""
import asyncio
import time

import httpx
import pytest
from fastapi import HTTPException

from backend import coingecko_reference as shared
from backend import shared_evm_policy_reference_rates as policy
from backend import eth_privy_policy_plan as eth
from backend import paper_route_costs as paper
from backend import extra_market_data as extra
from backend.coingecko_provider import COIN_IDS


def payload(now=None):
    now = int(time.time()) if now is None else now
    return {coin: {"usd": 1 if asset in ("USDC", "USDT") else 2000,
                   "last_updated_at": now}
            for asset, coin in COIN_IDS.items()}


def run(coro):
    return asyncio.run(coro)


def test_simultaneous_consumers_use_one_batch_and_cannot_mutate_cache():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=payload())
    async def check():
        cache = shared.SpotReferenceCache()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            results = await asyncio.gather(*(cache.fetch(client) for _ in range(40)))
            results[0]["ethereum"]["usd"] = 0
            assert (await cache.fetch(client))["ethereum"]["usd"] == 2000
        assert cache.requests == cache.successes == 1
        assert len(results) == 40
    run(check())
    assert len(calls) == 1
    assert set(calls[0].url.params["ids"].split(",")) == set(COIN_IDS.values())


@pytest.mark.parametrize("status", [429, 500, 401])
def test_failure_is_shared_without_retry_storm(status):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(status, headers={"Retry-After": "601"})
    async def check():
        cache = shared.SpotReferenceCache()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            errors = await asyncio.gather(*(cache.fetch(client) for _ in range(40)),
                                          return_exceptions=True)
        assert all(isinstance(e, shared.ReferenceUnavailable) for e in errors)
        assert all(e.rate_limited == (status == 429) for e in errors)
        if status == 429:
            assert all(600 < e.retry_in <= 601 for e in errors)
        assert cache.successes == 0
    run(check())
    assert len(calls) == 1


def test_configuration_change_invalidates_batch_and_uses_headers_only(monkeypatch):
    monkeypatch.setenv("MININEX_COINGECKO_PRO_API_KEY", "first-test-key")
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=payload())
    async def check():
        cache = shared.SpotReferenceCache()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await cache.fetch(client)
            monkeypatch.setenv("MININEX_COINGECKO_PRO_API_KEY", "rotated-test-key")
            await cache.fetch(client)
            monkeypatch.delenv("MININEX_COINGECKO_PRO_API_KEY")
            await cache.fetch(client)
    run(check())
    assert len(calls) == 3
    assert calls[0].headers["x-cg-pro-api-key"] == "first-test-key"
    assert calls[1].headers["x-cg-pro-api-key"] == "rotated-test-key"
    assert calls[2].url.host == "api.coingecko.com"
    assert all("test-key" not in str(r.url) for r in calls)


@pytest.mark.parametrize("damage", ["stale", "future", "offpeg", "missing", "nan", "bool"])
def test_live_rejects_invalid_pair_without_refetching_each_owner(monkeypatch, damage):
    from backend import alternative_usd_reference as alt
    monkeypatch.setattr(alt, "alternative_references", alt.AlternativeUSDReferences())
    data = payload()
    if damage == "stale": data["chainlink"]["last_updated_at"] -= 91
    if damage == "future": data["chainlink"]["last_updated_at"] += 60
    if damage == "offpeg": data["usd-coin"]["usd"] = 0.8
    if damage == "missing": del data["chainlink"]
    if damage == "nan": data["chainlink"]["usd"] = "NaN"
    if damage == "bool": data["chainlink"]["usd"] = True
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=data)
    original = httpx.AsyncClient
    monkeypatch.setattr(shared.httpx, "AsyncClient", lambda **kw:
                        original(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(policy, "spot_references", shared.SpotReferenceCache())
    async def check():
        for _ in range(20):
            with pytest.raises(HTTPException) as err:
                await policy.fetch_evm_policy_reference_rates("LINK", "USDC")
            assert err.value.status_code == 503
        # One bad token does not poison a fresh independent pair.
        if damage != "offpeg":
            await policy.fetch_evm_policy_reference_rates("ETH", "USDC")
    run(check())
    assert sum(r.url.host == "api.coingecko.com" for r in calls) == 1
    assert len(calls) == 4  # one shared fallback discovery/batch, never per owner


def test_expired_refresh_failure_never_returns_previous_success(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(shared.time, "monotonic", lambda: clock[0])
    responses = [httpx.Response(200, json=payload()), httpx.Response(503)]
    async def check():
        cache = shared.SpotReferenceCache()
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: responses.pop(0))) as client:
            await cache.fetch(client)
            clock[0] += 151
            with pytest.raises(shared.ReferenceUnavailable):
                await cache.fetch(client)
            with pytest.raises(shared.ReferenceUnavailable):
                await cache.fetch(client)
        assert cache.requests == 2
    run(check())


def test_market_policy_legacy_eth_and_paper_share_same_snapshot(monkeypatch):
    from backend import alternative_usd_reference as alt
    monkeypatch.setattr(alt, "alternative_references", alt.AlternativeUSDReferences())
    cache = shared.SpotReferenceCache()
    for module in (policy, eth, paper, extra):
        monkeypatch.setattr(module, "spot_references", cache)
    monkeypatch.setattr(paper, "_LAST_ATTEMPT", 0)
    monkeypatch.setattr(paper, "_CACHE", {})
    data = payload()
    del data["usd-coin"]  # PAPER gas requires no stablecoin quote.
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=data)
    async def rpc(client, url, method, params, request_id):
        return hex(int(url)) if method == "eth_chainId" else hex(10**9)
    monkeypatch.setattr(paper, "_rpc_url", str)
    monkeypatch.setattr(paper, "_receipt_rpc", rpc)
    original = httpx.AsyncClient
    monkeypatch.setattr(shared.httpx, "AsyncClient", lambda **kw:
                        original(transport=httpx.MockTransport(handler), **kw))
    async def check():
        async with httpx.AsyncClient() as client:
            await paper.refresh_paper_costs(client)
            assert set(paper._CACHE) == set(paper._GAS_UNITS)
            assert extra.ExtraMarketData().ingest_gecko(await cache.fetch(client)) == 10
            assert await eth.fetch_reference_prices() == data
            await policy.fetch_evm_policy_reference_rates("LINK", "USDT")
            with pytest.raises(HTTPException):
                await policy.fetch_evm_policy_reference_rates("LINK", "USDC")
    run(check())
    assert sum(r.url.host == "api.coingecko.com" for r in calls) == 1
    assert len(calls) == 4
