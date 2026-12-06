"""Explicit operator-only, one-shot account usage read; no public API route.

Run `python -m backend.coingecko_usage_audit` in the server environment.
Credentials stay in the header; never output raw responses or exceptions.
This is NOT called by trading, startup or a recurring task.
"""
import asyncio
import json
import os
from datetime import datetime, timezone

import httpx

from .coingecko_provider import PRO_BASE

FIELDS = (
    "rate_limit_request_per_minute", "monthly_call_credit",
    "current_total_monthly_calls", "current_remaining_monthly_calls",
    "api_key_rate_limit_request_per_minute", "api_key_monthly_call_credit",
    "api_key_current_total_monthly_calls",
)
REQUIRED = FIELDS[:4]


def parse_usage(payload):
    if type(payload) is not dict:
        raise ValueError("Invalid usage schema")
    result = {}
    for key in FIELDS:
        value = payload.get(key)
        if value is None and key not in REQUIRED:
            continue
        if type(value) is not int or not 0 <= value <= 10**15:
            raise ValueError("Invalid usage count")
        result[key] = value
    # Account totals cannot identify Nexus when projects share a key, nor do
    # calls establish a dollar price or the subscription's billing-cycle dates.
    return {"scope":"COINGECKO_ACCOUNT_AND_CURRENT_KEY", "counts":result,
            "nexus_attribution":"UNVERIFIED", "subscription_price_usd":None}


async def read_account_usage(*, environ=None, transport=None):
    env = os.environ if environ is None else environ
    key = str(env.get("MININEX_COINGECKO_PRO_API_KEY", "")).strip()
    if not key:
        return {"status":"UNAVAILABLE", "reason":"PAID_KEY_NOT_CONFIGURED"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12),follow_redirects=False,
                                     transport=transport) as client:
            response = await client.get(PRO_BASE+"/key",headers={"x-cg-pro-api-key":key})
        if response.status_code != 200:
            return {"status":"UNAVAILABLE", "http_status":response.status_code}
        result = parse_usage(response.json())
        return {"status":"VERIFIED", "observed_at":datetime.now(timezone.utc).isoformat(), **result}
    except (httpx.HTTPError, ValueError, TypeError):
        return {"status":"UNAVAILABLE", "reason":"USAGE_NOT_VERIFIABLE"}


def main():
    result = asyncio.run(read_account_usage())
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "VERIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
