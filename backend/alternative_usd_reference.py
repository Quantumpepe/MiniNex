"""Public USD references only: no credentials, trading or stablecoin parity.

Missing markets and stale provider timestamps fail closed. Exchange metadata
must confirm an exact, enabled spot/USD pair before a ticker can be used.
"""
import asyncio
import copy
from datetime import datetime
from email.utils import parsedate_to_datetime
import math
from decimal import Decimal, InvalidOperation
import time

import httpx

from .coingecko_provider import COIN_IDS

BITSTAMP = "https://www.bitstamp.net/api/v2"
COINBASE = "https://api.exchange.coinbase.com"


def quote(asset, row, provider, now):
    if type(row) is not dict:
        raise ValueError("Missing ticker")
    if provider == "BITSTAMP":
        raw_time = row.get("timestamp")
        if type(raw_time) is not str or not raw_time.isascii() or not raw_time.isdecimal():
            raise ValueError("Missing provider timestamp")
        stamp = int(raw_time)
        price = row.get("last")
    else:
        parsed = datetime.fromisoformat(row["time"].replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("Missing provider timezone")
        stamp = int(parsed.timestamp())
        price = row.get("price")
    if not now - 90 <= stamp <= now + 5:
        raise ValueError("Stale provider timestamp")
    values = []
    for raw in (price, row.get("bid"), row.get("ask")):
        if type(raw) not in (str, int, float, Decimal):
            raise ValueError("Invalid ticker number")
        value = Decimal(str(raw))
        if not value.is_finite() or not 0 < value < Decimal("1e12"):
            raise ValueError("Invalid ticker price")
        values.append(value)
    last, bid, ask = values
    if ask < bid or (ask-bid)/bid > Decimal("0.025") or not bid*Decimal("0.975") <= last <= ask*Decimal("1.025"):
        raise ValueError("Unreliable market spread")
    if asset in ("USDC", "USDT") and not Decimal("0.95") <= last <= Decimal("1.05"):
        raise ValueError("Stablecoin depeg")
    return {"usd": str(last), "last_updated_at": stamp,
            "reference_provider": provider, "reference_market": asset + "/USD"}


class AlternativeUSDReferences:
    def __init__(self):
        self._lock = asyncio.Lock()
        self._cache = {}
        self._next = {}
        self.requests = 0

    async def _get(self, client, key, url, ttl):
        # Caller holds the lock: concurrent owners reuse success AND failure.
        now = time.monotonic()
        if now < self._next.get(key, 0):
            return self._cache.get(key)
        self._cache.pop(key, None)
        self._next[key] = now + 60
        self.requests += 1
        try:
            response = await client.get(url, headers={"Accept": "application/json"},
                                        timeout=7, follow_redirects=False)
            if response.status_code == 429:
                delay = 300
                raw = response.headers.get("Retry-After")
                try:
                    hint = int(raw) if raw.isascii() and raw.isdecimal() else math.ceil(parsedate_to_datetime(raw).timestamp()-time.time())
                    delay = max(delay, min(3600, hint))
                except (AttributeError, TypeError, ValueError, OverflowError):
                    pass
                self._next[key] = time.monotonic() + delay
            response.raise_for_status()
            if len(response.content) > 2_000_000:
                raise ValueError("Oversized reference response")
            value = response.json()
            self._cache[key] = value
            self._next[key] = time.monotonic() + ttl
            return value
        except (httpx.HTTPError, ValueError):
            return None

    async def fetch(self, assets, client=None):
        assets = tuple(dict.fromkeys(assets))
        if any(a not in COIN_IDS for a in assets):
            raise ValueError("Unknown reference asset")
        if not assets:
            return {}
        if client is None:
            async with httpx.AsyncClient(timeout=7, follow_redirects=False) as owned:
                return await self.fetch(assets, owned)
        async with self._lock:
            markets, tickers = await asyncio.gather(
                self._get(client, "bs_markets", BITSTAMP+"/markets/", 3600),
                self._get(client, "bs_tickers", BITSTAMP+"/ticker/", 60))
            enabled = {r.get("name") for r in markets if type(r) is dict
                       and r.get("base_currency") in assets
                       and r.get("counter_currency") == "USD"
                       and r.get("name") == r.get("base_currency")+"/USD"
                       and r.get("market_type") == "SPOT"
                       and r.get("trading") == "Enabled"
                       and r.get("matching") == "Enabled"} if type(markets) is list else set()
            result = {}
            for row in tickers if type(tickers) is list else []:
                if type(row) is not dict or row.get("market") not in enabled or row.get("market_type") != "SPOT":
                    continue
                asset = row["market"].split("/")[0]
                try:
                    result[COIN_IDS[asset]] = quote(asset, row, "BITSTAMP", int(time.time()))
                except (ValueError, TypeError, KeyError, InvalidOperation, OverflowError):
                    continue
            missing = [a for a in assets if COIN_IDS[a] not in result]
            if missing:
                products = await self._get(client, "cb_products", COINBASE+"/products", 3600)
                enabled = {r.get("id") for r in products if type(r) is dict
                           and r.get("base_currency") in missing
                           and r.get("quote_currency") == "USD"
                           and r.get("id") == r.get("base_currency")+"-USD"
                           and r.get("status") == "online"
                           and r.get("trading_disabled") is False
                           and r.get("cancel_only") is False
                           and r.get("auction_mode") is False} if type(products) is list else set()
                # Sequential bounded public reads; no burst per wallet or asset.
                for asset in missing:
                    product = asset+"-USD"
                    if product not in enabled:
                        continue
                    row = await self._get(client, product, COINBASE+"/products/"+product+"/ticker", 60)
                    try:
                        result[COIN_IDS[asset]] = quote(asset, row, "COINBASE", int(time.time()))
                    except (ValueError, TypeError, KeyError, InvalidOperation, OverflowError, AttributeError):
                        continue
            # A slow second provider may have aged the first provider's quotes.
            now = int(time.time())
            return copy.deepcopy({k: v for k, v in result.items()
                                  if now-90 <= v["last_updated_at"] <= now+5})


alternative_references = AlternativeUSDReferences()


async def fetch_verified_references(primary, assets, client=None):
    from .shared_evm_policy_reference_rates import _price
    try:
        payload = await primary.fetch(client) if client is not None else await primary.fetch()
    except (httpx.HTTPError, ValueError, TypeError):
        payload = {}
    missing = []
    for asset in assets:
        try:
            _price(payload, asset, int(time.time()))
        except (ValueError, TypeError):
            missing.append(asset)
    if missing:
        payload = copy.deepcopy(payload)
        payload.update(await alternative_references.fetch(missing, client))
    if not payload:
        raise ValueError("Fresh USD references unavailable")
    return payload


def reference_source(snapshot):
    sources = sorted({r.get("reference_provider", "COINGECKO")
                      for r in snapshot.values() if type(r) is dict and "usd" in r})
    return "+".join(sources) or "UNAVAILABLE"
