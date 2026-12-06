"""Process-wide, single-flight spot references; consumers enforce freshness.

Contains market data only, never wallets, balances, budgets or execution state.
Failed/partial batches are also rate bounded so each owner cannot cause a retry.
"""
from __future__ import annotations

import asyncio
import copy
from email.utils import parsedate_to_datetime
import math
import logging
import time

import httpx

from .coingecko_provider import COIN_IDS, coingecko_request_settings
from .coingecko_usage import tracked_get

LOG = logging.getLogger("mininex.spot_reference")

class ReferenceUnavailable(ValueError):
    def __init__(self, retry_in: float, *, rate_limited: bool = False):
        super().__init__("Shared USD reference unavailable")
        self.retry_in = retry_in
        self.rate_limited = rate_limited


class SpotReferenceCache:
    def __init__(self):
        self._lock = asyncio.Lock()
        self._identity = None
        self._payload = None
        self._next_attempt = 0.0
        self._failures = 0
        self._rate_limited = False
        self.requests = 0
        self.successes = 0

    async def fetch(self, client=None) -> dict:
        endpoint, headers, interval = coingecko_request_settings("/simple/price")
        # Include authentication changes, without exposing credentials in diagnostics.
        identity = (endpoint, tuple(sorted(headers.items())), interval)
        async with self._lock:
            if identity != self._identity:
                self._identity = identity
                self._payload = None
                self._next_attempt = 0.0
                self._failures = 0
                self._rate_limited = False
            now = time.monotonic()
            if now < self._next_attempt:
                if self._payload is not None:
                    return copy.deepcopy(self._payload)
                raise ReferenceUnavailable(self._next_attempt-now,
                                           rate_limited=self._rate_limited)
            # Do not reuse the previous batch after a failed refresh. No timestamp
            # is ever rewritten: LIVE validates the original provider timestamp.
            self._payload = None
            self._next_attempt = now + interval
            self.requests += 1
            try:
                if client is None:
                    async with httpx.AsyncClient(timeout=httpx.Timeout(7),
                                                 follow_redirects=False) as owned:
                        response = await self._request(owned, endpoint, headers)
                else:
                    response = await self._request(client, endpoint, headers)
                if response.status_code == 429:
                    self._rate_limited = True
                    self._failures += 1
                    delay = max(interval, min(1800, 300 * 2**min(self._failures-1, 5)))
                    raw = response.headers.get("Retry-After")
                    try:
                        hint = (int(raw) if raw.isascii() and raw.isdecimal()
                                else math.ceil(parsedate_to_datetime(raw).timestamp()-time.time()))
                        delay = max(delay, min(3600, max(0, hint)))
                    except (AttributeError, ValueError, TypeError, OverflowError):
                        pass
                    self._next_attempt = time.monotonic() + delay
                    LOG.warning("Shared CoinGecko batch rate limited; retry in %s seconds", delay)
                    raise ReferenceUnavailable(delay, rate_limited=True)
                response.raise_for_status()
                if len(response.content) > 24_000:
                    raise ValueError("Oversized USD reference")
                payload = response.json()
                if type(payload) is not dict or not any(k in payload for k in COIN_IDS.values()):
                    raise ValueError("Invalid USD reference batch")
                self._payload = copy.deepcopy(payload)
                self._next_attempt = time.monotonic() + interval
                self._failures = 0
                self._rate_limited = False
                self.successes += 1
                return copy.deepcopy(payload)
            except ReferenceUnavailable:
                raise
            except (httpx.HTTPError, ValueError, TypeError):
                self._failures += 1
                self._rate_limited = False
                delay = max(interval, min(1800, 120 * 2**min(self._failures, 4)))
                self._next_attempt = time.monotonic() + delay
                LOG.warning("Shared CoinGecko batch unavailable; retry in %s seconds", delay)
                raise ReferenceUnavailable(delay) from None

    @staticmethod
    async def _request(client, endpoint, headers):
        return await tracked_get(client, endpoint, category="spot", params={
            "ids": ",".join(dict.fromkeys(COIN_IDS.values())),
            "vs_currencies": "usd", "include_last_updated_at": "true",
        }, headers={"Accept": "application/json", **headers})


spot_references = SpotReferenceCache()
