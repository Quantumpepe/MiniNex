"""Historical USD price proof for already mined MiniNex EVM transactions.

A current spot quote is NEVER a valid historical gas/cost basis. This
small reader accepts only CoinGecko's near-execution 5-minute observation
within the supported recent public history. Older/missing data fails closed
rather than silently assuming stablecoin parity or zero network costs.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import json
import logging
import time
import asyncio
import copy
from collections import OrderedDict
import weakref

import httpx
from fastapi import HTTPException

from .coingecko_provider import coingecko_request_settings, COIN_IDS
from .coingecko_usage import tracked_get

# Keep the historical EVM-asset allowlist; resolve IDs centrally.
_IDS={asset: COIN_IDS[asset] for asset in (
    "ETH", "BNB", "POL", "AVAX", "LINK", "QNT", "UNI", "ARB", "USDC", "USDT"
)}
LOG=logging.getLogger("mininex.real_historical_usd")
_MAX_QUOTE_GAP=180
_MAX_HISTORY_AGE=90*86400


def pick_historical_usd_observation(
    *,asset:str,block_unix:int,now:int,payload:object,
)->dict:
    """Only an independently fetched close timestamp near the actual block."""
    if (type(asset) is not str or asset not in _IDS
            or type(block_unix) is not int or type(now) is not int
            or block_unix<=0 or block_unix>now+10
            or now-block_unix>_MAX_HISTORY_AGE
            or type(payload) is not dict
            or type(payload.get("prices")) is not list):
        raise ValueError("No near-execution historical USD price evidence")
    candidates=[]
    for point in payload["prices"]:
        if type(point) not in (list,tuple) or len(point)!=2:
            raise ValueError("Invalid historical rate series shape")
        when,raw=point
        if (type(when) not in (int,Decimal)
                or type(raw) not in (int,float,str,Decimal)
                or when<=0):
            raise ValueError("Invalid historical rate value")
        try:
            price=Decimal(str(raw))
        except (InvalidOperation,ValueError,TypeError):
            raise ValueError("Invalid historical USD rate") from None
        if not price.is_finite() or price<=0 or price>=Decimal("1e12"):
            raise ValueError("Invalid historical USD rate")
        second=int(Decimal(when)/Decimal(1000))
        gap=abs(second-block_unix)
        if gap<=_MAX_QUOTE_GAP:
            candidates.append((gap,second,price))
    if not candidates:
        raise ValueError("Provider has no real price near execution block")
    _,timestamp,price=min(candidates,key=lambda x:(x[0],x[1]))
    if asset in ("USDT","USDC") and not Decimal("0.95")<=price<=Decimal("1.05"):
        raise ValueError("Stablecoin depeg requires independent fee review")
    return {
        "mode":"HISTORICAL_EXECUTION_USD_REFERENCE_ONLY",
        "asset":asset,"provider":"COINGECKO_MARKET_CHART_RANGE",
        "provider_asset_id":_IDS[asset],
        "execution_block_unix":block_unix,
        "rate_observed_unix":timestamp,
        "rate_age_seconds":abs(timestamp-block_unix),
        "usd_price":format(price,"f"),
        "onchain_execution_finality_verified_by_this_rate":False,
        "fifo_cost_basis_proved_by_this_rate":False,
    }


async def _fetch_recent_historical_usd_observation(
    *,asset:str,block_unix:int,client:httpx.AsyncClient,
    now:int|None=None,
)->dict:
    """No arbitrary client-selected markets or historical price placeholders."""
    current=int(time.time()) if now is None else now
    if (type(client) is not httpx.AsyncClient
            or asset not in _IDS
            or type(block_unix) is not int
            or block_unix>current+10
            or current-block_unix>_MAX_HISTORY_AGE):
        raise ValueError("Recent exact historical rate unavailable")
    # Use the original mined block's window, not the current spot quote,
    # when a confirmed receipt takes more than one day to reconcile.
    start=max(0,block_unix-3600)
    end=min(current,block_unix+3600)
    if end<=start:
        raise ValueError("Historical market range unavailable")
    endpoint, auth_headers, _ = coingecko_request_settings(
        f"/coins/{_IDS[asset]}/market_chart/range")
    try:
        res=await tracked_get(client, endpoint, category="history",
            params={"vs_currency":"usd","from":start,"to":end},
            headers={"Accept":"application/json", **auth_headers})
        if res.status_code == 429:
            raw = res.headers.get("Retry-After", "300")
            delay = max(300, min(3600, int(raw))) if raw.isascii() and raw.isdecimal() else 300
            raise HTTPException(503, "Historical provider rate limited",
                                headers={"Retry-After": str(delay)})
        res.raise_for_status()
        if len(res.content)>120000:
            raise ValueError("Oversized historical provider data")
        payload=json.loads(res.content.decode("utf-8"),parse_float=Decimal)
        return pick_historical_usd_observation(
            asset=asset,block_unix=block_unix,now=current,payload=payload)
    except (httpx.HTTPError,UnicodeDecodeError,ValueError,TypeError):
        LOG.warning("Original historical USD reference missing")
        raise HTTPException(503,"Cannot value execution costs at historical rate") from None


_HISTORY_STATES = weakref.WeakKeyDictionary()


async def fetch_recent_historical_usd_observation(*, asset, block_unix, client, now=None):
    """Coalesce exact execution lookups; bounded positive/negative evidence cache.

Serialized history is independent of spot and trading. Only successful validated
historical observations are cached; spot data can never enter this path.
"""
    current = int(time.time()) if now is None else now
    if (asset not in _IDS or type(block_unix) is not int or block_unix <= 0
            or block_unix > current+10 or current-block_unix > _MAX_HISTORY_AGE):
        raise ValueError("Recent exact historical rate unavailable")
    endpoint, headers, _ = coingecko_request_settings(f"/coins/{_IDS[asset]}/market_chart/range")
    identity = (endpoint, tuple(sorted(headers.items())), block_unix)
    provider_key = ("provider", endpoint.split("/coins/")[0], tuple(sorted(headers.items())))
    loop = asyncio.get_running_loop()
    lock, entries = _HISTORY_STATES.setdefault(loop, (asyncio.Lock(), OrderedDict()))
    async with lock:
        blocked = entries.get(provider_key)
        if blocked and time.monotonic() < blocked[0]:
            raise HTTPException(503, "Historical provider rate limited")
        cached = entries.get(identity)
        if cached and time.monotonic() < cached[0]:
            entries.move_to_end(identity)
            if cached[1] is None:
                raise HTTPException(503, "Cannot value execution costs at historical rate")
            return copy.deepcopy(cached[1])
        try:
            result = await _fetch_recent_historical_usd_observation(
                asset=asset, block_unix=block_unix, client=client, now=current)
        except HTTPException as exc:
            entries[identity] = (time.monotonic()+300, None)
            if exc.headers and "Retry-After" in exc.headers:
                entries[provider_key] = (time.monotonic()+int(exc.headers["Retry-After"]), None)
            raise
        else:
            entries[identity] = (time.monotonic()+300, copy.deepcopy(result))
            return result
        finally:
            while len(entries) > 128:
                entries.popitem(last=False)
