"""Process-lifetime transport counts, NOT account billing/credits.

Never include URLs, asset/wallet identifiers, credentials or response bodies.
An operator can inspect snapshot() or minute-bounded structured log records.
"""
from collections import Counter
import json
import logging
import time
from uuid import uuid4

LOG = logging.getLogger("mininex.coingecko_usage")
# Uvicorn configures its own loggers, not the application's INFO logger.
# Emit only this secret-free telemetry stream, without enabling verbose HTTP logs.
if not LOG.handlers:
    LOG.addHandler(logging.StreamHandler())
LOG.setLevel(logging.INFO)
LOG.propagate = False
_counts = Counter()
_last_log = None
_started = time.monotonic()
_process = uuid4().hex[:12]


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
        now = time.monotonic()
        if _last_log is None or now-_last_log >= 60:
            _last_log = now
            LOG.info("CoinGecko process request counters (not billed credits): %s",
                     json.dumps({"process":_process,"uptime_seconds":int(now-_started),
                                 "counts":snapshot()},sort_keys=True))
