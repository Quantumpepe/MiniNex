"""Read-only server-side portfolio observations; no signing or execution."""
from __future__ import annotations

import asyncio
import logging
import math
import time
from decimal import Decimal, InvalidOperation

import psycopg
from psycopg.rows import dict_row
from fastapi import HTTPException
from .storage import _db_url, _ensure_schema, _safe_did
from .wallet_balances import get_wallet_balances
from .multicoin_evm_balances import get_multicoin_evm_balances
from .native_coin_balances import get_native_balances

LOG = logging.getLogger("mininex.portfolio_history")
INTERVAL = 300
ASSETS = ("BTC", "ETH", "BNB", "SOL", "XRP", "TRX", "POL", "AVAX",
          "LINK", "QNT", "UNI", "ARB", "USDC", "USDT")
WRAPPED = {"ETH": "WETH", "BNB": "WBNB", "POL": "WPOL", "AVAX": "WAVAX"}


def _quantity(row):
    if not isinstance(row, dict) or row.get("status") != "verified":
        return None
    try:
        v = Decimal(row["balance"])
        if v.is_finite() and 0 <= v < Decimal("1e24"):
            return v
    except (InvalidOperation, TypeError, KeyError, ValueError):
        pass
    return None


def portfolio_observation(core, evm, native, markets):
    """Use the same underlying assets and stable USD reference as Home.

    Never substitute zero for an unavailable balance or unverified price.
    Incomplete valuations are never persisted as total wallet equity.
    """
    if not all(isinstance(r, dict) and r.get("wallet_ownership_verified") is True
               for r in (core, evm, native)):
        return None
    if (core.get("mode"), evm.get("mode"), native.get("mode")) != (
            "VERIFIED_READ_ONLY", "REAL_MAINNET_BALANCES_READ_ONLY",
            "NATIVE_MAINNET_BALANCES_READ_ONLY"):
        return None
    total = Decimal(0)
    coverage = []
    for asset in ASSETS:
        rows = (core.get("balances", {}) if asset in ("BTC", "ETH", "USDC", "USDT")
                else native.get("assets", {}) if asset in ("SOL", "XRP", "TRX")
                else evm.get("assets", {}))
        row = rows.get(asset)
        qty = _quantity(row)
        status = "full"
        if asset in WRAPPED:
            w = _quantity(evm.get("wrapped_assets", {}).get(WRAPPED[asset]))
            if qty is None and w is None:
                status = "unknown"
            elif qty is None:
                qty, status = w, "wrapped"
            elif w is None:
                status = "native"
            else:
                qty += w
        elif qty is None:
            status = "absent" if isinstance(row, dict) and row.get("status") == "wallet_missing" else "unknown"
        if qty is not None and qty > 0:
            quote = markets.get(asset, {})
            try:
                price = (Decimal(1) if asset in ("USDC", "USDT") else
                         Decimal(str(quote.get("price_usdt")))
                         if quote.get("market_data_valid") is True else None)
                if price is None or not price.is_finite() or not 0 < price < Decimal("1e24"):
                    raise ValueError("unverified price")
                total += qty * price
            except (InvalidOperation, ValueError, TypeError):
                status = "unpriced"
        coverage.append(asset + ":" + status)
    if any(not p.endswith((":full", ":absent")) for p in coverage):
        return None
    if total >= Decimal("1e24"):
        return None
    return total.quantize(Decimal("0.01")), "|".join(coverage)


def _loses_coverage(before, after):
    known = {"full": 3, "native": 1, "wrapped": 2, "absent": 3}
    new = dict(p.split(":", 1) for p in after.split("|"))
    for part in before.split("|"):
        asset, status = part.split(":", 1)
        old = known.get(status, 0)
        if (old & known.get(new.get(asset), 0)) != old:
            return True
    return False


def _claim_due():
    url = _db_url()
    _ensure_schema(url)
    with psycopg.connect(url, connect_timeout=6, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO mininex_portfolio_schedule(privy_did)
                           SELECT privy_did FROM mininex_accounts
                           ON CONFLICT DO NOTHING""")
            # Stagger users across cycles. Atomic leases prevent duplicate polls
            # even if two API instances temporarily overlap during a deploy.
            cur.execute("""WITH due AS (
                SELECT privy_did FROM mininex_portfolio_schedule
                WHERE next_at <= now() ORDER BY next_at, privy_did
                LIMIT 4 FOR UPDATE SKIP LOCKED
              ) UPDATE mininex_portfolio_schedule s
                SET next_at=now()+interval '5 minutes'
                FROM due WHERE s.privy_did=due.privy_did
                RETURNING s.privy_did""")
            return [r["privy_did"] for r in cur.fetchall()]


def _save(did, at, observation):
    value, coverage = observation
    url = _db_url()
    _ensure_schema(url)
    with psycopg.connect(url, connect_timeout=6, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            # Serialize for the same user; stale or degraded observations
            # must not turn an RPC outage into an apparent portfolio loss.
            cur.execute("INSERT INTO mininex_accounts(privy_did) VALUES (%s) ON CONFLICT DO NOTHING", (did,))
            cur.execute("INSERT INTO mininex_portfolio_schedule(privy_did) VALUES (%s) ON CONFLICT DO NOTHING", (did,))
            cur.execute("SELECT privy_did FROM mininex_portfolio_schedule WHERE privy_did=%s FOR UPDATE", (did,))
            if not cur.fetchone():
                return
            cur.execute("""SELECT at_ms, coverage FROM mininex_portfolio_observations
                           WHERE privy_did=%s ORDER BY at_ms DESC LIMIT 1""", (did,))
            previous = cur.fetchone()
            if previous and (previous["at_ms"] >= at or
                    _loses_coverage(previous["coverage"], coverage)):
                return
            cur.execute("""INSERT INTO mininex_portfolio_observations
                           (privy_did,at_ms,value_usd,coverage)
                           VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                        (did, at, value, coverage))
            # Observed LIVE history is durable. UI windows never delete it.
            return {"at": at, "value": float(value), "coverage": coverage}


def read_portfolio_history(did, *, before_ms=None, after_ms=0, limit=1000):
    did = _safe_did(did)
    if (type(limit) is not int or not 1 <= limit <= 2500
            or type(after_ms) is not int or after_ms < 0
            or (before_ms is not None and (type(before_ms) is not int or before_ms <= 0))):
        raise HTTPException(422, "Invalid history cursor")
    before_ms = before_ms if before_ms is not None else int(time.time()*1000)+1
    try:
        url = _db_url()
        _ensure_schema(url)
        with psycopg.connect(url, connect_timeout=6, row_factory=dict_row) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT at_ms,value_usd,coverage
                    FROM mininex_portfolio_observations
                    WHERE privy_did=%s AND at_ms > %s AND at_ms < %s
                    ORDER BY at_ms DESC LIMIT %s""",
                    (did, after_ms, before_ms, limit+1))
                rows = cur.fetchall()
        more = len(rows) > limit
        rows = rows[:limit]
        return {"mode": "LIVE_WALLET_HISTORY", "currency": "USD",
                "next_before": rows[-1]["at_ms"] if more else None,
                "points": [{"at": r["at_ms"], "value": float(r["value_usd"]),
                            "coverage": r["coverage"]} for r in reversed(rows)]}
    except (psycopg.Error, ValueError):
        raise HTTPException(503, "Portfolio history unavailable") from None


class PortfolioHistoryWorker:
    def __init__(self, market, extra):
        self.market, self.extra = market, extra
        self.task = None

    async def start(self):
        if self.task is None:
            self.task = asyncio.create_task(self._loop(), name="mininex-portfolio-history")

    async def stop(self):
        task, self.task = self.task, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _observe(self, did):
        try:
            core, evm, native = await asyncio.wait_for(asyncio.gather(
                get_wallet_balances(did), get_multicoin_evm_balances(did),
                get_native_balances(did)), timeout=60)
            markets = self.market.snapshot()["markets"]
            markets.update(self.extra.snapshot())
            value = portfolio_observation(core, evm, native, markets)
            if value is not None:
                await asyncio.to_thread(_save, did, int(time.time()*1000), value)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOG.warning("Portfolio observation unavailable; will retry next cycle")

    async def _loop(self):
        while True:
            try:
                users = await asyncio.to_thread(_claim_due)
                await asyncio.gather(*(self._observe(did) for did in users))
            except asyncio.CancelledError:
                raise
            except Exception:
                LOG.warning("Portfolio history scheduler unavailable")
            await asyncio.sleep(10)


async def capture_portfolio_snapshot(did, market, extra):
    did = _safe_did(did)
    results = await asyncio.gather(get_wallet_balances(did),
        get_multicoin_evm_balances(did), get_native_balances(did), return_exceptions=True)
    sources = {key: value if isinstance(value, dict) else None
               for key, value in zip(("core", "evm", "native"), results)}
    markets = {**market.snapshot()["markets"], **extra.snapshot()}
    observation = portfolio_observation(sources["core"], sources["evm"], sources["native"], markets)
    point, durable = None, False
    if observation is not None:
        try:
            point = await asyncio.to_thread(_save, did, int(time.time()*1000), observation)
            durable = point is not None
        except Exception:
            LOG.warning("LIVE snapshot persistence unavailable")
    return {"mode": "LIVE_WALLET_SNAPSHOT", "sources": sources,
            "point": point, "history_saved": durable}
