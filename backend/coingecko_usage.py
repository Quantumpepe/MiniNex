"""Process-lifetime transport counts, NOT account billing/credits.

Never include URLs, asset/wallet identifiers, credentials or response bodies.
An operator can inspect snapshot() or minute-bounded structured log records.
"""
from collections import Counter
import logging
import time

LOG = logging.getLogger("mininex.coingecko_usage")
_counts = Counter()
_last_log = 0.0


def snapshot():
    return dict(_counts)


async def tracked_get(client, endpoint, *, category, **kwargs):
    global _last_log
    if category not in ("spot", "history"):
        raise ValueError("Unknown CoinGecko request category")
    _counts[category+".attempts"] += 1
    try:
        response = await client.get(endpoint, **kwargs)
        _counts[category+".http_"+str(response.status_code)] += 1
        return response
    except Exception:
        _counts[category+".transport_errors"] += 1
        raise
    finally:
        if time.monotonic()-_last_log >= 60:
            _last_log = time.monotonic()
            LOG.info("CoinGecko process request counters (not billed credits): %s", snapshot())
