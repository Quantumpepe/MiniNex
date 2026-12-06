"""Owner-scoped home history: one connection, no valuation/price/network work.

Preserve the independently validated journals and explicit per-source failures.
No shared response cache, PAPER data, execution or fee inference.
"""
import logging

import psycopg
from fastapi import HTTPException

from .storage import _safe_did, _db_url, _ensure_schema
from .shared_evm_fill_history import get_owner_evm_fill_history
from .native_live_order_status import get_owner_native_live_order_status

ASSETS = ("BTC", "ETH", "BNB", "SOL", "XRP", "TRX", "POL", "AVAX", "LINK", "QNT", "UNI", "ARB")
NATIVE = ("BTC", "SOL", "XRP", "TRX")
LOG = logging.getLogger("mininex.live_home_history")


def read_live_home_history(did, scope="ALL"):
    did = _safe_did(did)
    if scope != "ALL" and scope not in ASSETS:
        raise HTTPException(422, "Invalid live history scope")
    assets = ASSETS if scope == "ALL" else (scope,)
    sources = []
    db = _db_url()
    _ensure_schema(db)
    try:
        with psycopg.connect(db, connect_timeout=6) as conn:
            for asset in assets:
                for kind in (("evm", "native") if asset in NATIVE else ("evm",)):
                    source = {"asset": asset, "kind": kind, "status": "error", "report": None}
                    try:
                        # Failed SQL must roll back its savepoint before reading
                        # another independent source on the same connection.
                        with conn.transaction():
                            if kind == "evm":
                                report = get_owner_evm_fill_history(did, asset=asset, limit=20,
                                    _connection=conn, include_valuation=False)
                            else:
                                report = get_owner_native_live_order_status(did, asset=asset,
                                    limit=20, _connection=conn)
                        source.update(status="ready", report=report)
                    except (psycopg.Error, HTTPException, ValueError, TypeError, KeyError):
                        LOG.warning("LIVE home journal unavailable: %s %s", asset, kind)
                    sources.append(source)
    except psycopg.Error:
        raise HTTPException(503, "LIVE home history unavailable") from None
    available = sum(s["status"] == "ready" for s in sources)
    return {"mode": "OWNER_LIVE_HOME_HISTORY_ONLY", "scope": scope,
            "includes_simulation": False, "sources": sources,
            "status": "ready" if available == len(sources) else "partial" if available else "error"}
