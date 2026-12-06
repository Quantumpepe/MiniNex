"""Durable public chart observations. Never consumed by execution or signals."""
import asyncio
import logging
import math
import threading
import time
import psycopg
from psycopg.rows import dict_row
from .storage import _db_url, _ensure_schema

LOG=logging.getLogger("mininex.chart_archive")
ASSETS=("BTC","ETH","BNB","SOL","XRP","TRX","POL","AVAX","LINK","QNT","UNI","ARB")
_LOCKS={a:threading.Lock() for a in ASSETS}
_CACHE={}
_SAVED={}


def merge_points(*groups, now=None, limit=3600):
    now=time.time() if now is None else now
    points={}
    for group in groups:
        for p in group:
            if not isinstance(p,dict): continue
            at,price=p.get("timestamp"),p.get("price_usdt")
            if (type(at) not in (int,float) or type(price) not in (int,float)
                    or not math.isfinite(at) or not math.isfinite(price)
                    or price<=0 or not 0<=now-at<=86400): continue
            points[at]={"timestamp":at,"price_usdt":price}
    rows=sorted(points.values(),key=lambda p:p["timestamp"])
    count=max(1,min(limit,3600))
    if len(rows)<=count:return rows
    if count<3600:return rows[-count:]
    # Preserve both ends of the requested day, using actual observations only.
    return [rows[round(i*(len(rows)-1)/(count-1))] for i in range(count)]


def archived_history(asset, current, *, limit=3600):
    if asset not in ASSETS:raise ValueError("Unsupported chart asset")
    now=time.time()
    with _LOCKS[asset]:
        previous=_CACHE.get(asset)
        if previous and now-previous[0]<60:
            return merge_points(previous[1],current,now=now,limit=limit)
        valid=merge_points(current,now=now)
        minutes={int(p["timestamp"]*1000)//60000*60000:p for p in valid}
        try:
            url=_db_url();_ensure_schema(url)
            with psycopg.connect(url,connect_timeout=6,row_factory=dict_row) as conn:
                with conn.cursor() as cur:
                    pending={m:p for m,p in minutes.items() if p["timestamp"]>_SAVED.get(asset,{}).get(m,-1)}
                    if pending:
                        cur.executemany("""INSERT INTO mininex_market_chart_observations
                            (asset,minute_ms,at_ms,price_usdt) VALUES (%s,%s,%s,%s)
                            ON CONFLICT (asset,minute_ms) DO UPDATE
                            SET at_ms=EXCLUDED.at_ms,price_usdt=EXCLUDED.price_usdt
                            WHERE EXCLUDED.at_ms>mininex_market_chart_observations.at_ms""",
                            [(asset,minute,int(p["timestamp"]*1000),p["price_usdt"])
                             for minute,p in pending.items()])
                    cur.execute("""SELECT at_ms,price_usdt FROM mininex_market_chart_observations
                        WHERE asset=%s AND minute_ms>=%s ORDER BY minute_ms""",
                        (asset,int((now-86400)*1000)//60000*60000))
                    saved=[{"timestamp":r["at_ms"]/1000,"price_usdt":float(r["price_usdt"])} for r in cur.fetchall()]
            _SAVED[asset]={int(p["timestamp"]*1000)//60000*60000:p["timestamp"] for p in saved}
            merged=merge_points(saved,valid,now=now)
            _CACHE[asset]=(now,merged)
            return merge_points(merged,now=now,limit=limit)
        except Exception:
            LOG.warning("Durable chart archive unavailable for %s",asset)
            return merge_points(previous[1] if previous else [],valid,now=now,limit=limit)


class MarketChartArchiveWorker:
    def __init__(self,market,extra):self.market,self.extra,self.task=market,extra,None
    async def start(self):
        if self.task is None:self.task=asyncio.create_task(self._loop(),name="market-chart-archive")
    async def stop(self):
        task,self.task=self.task,None
        if task:
            task.cancel();await asyncio.gather(task,return_exceptions=True)
    async def _loop(self):
        while True:
            for asset in ASSETS:
                try:
                    source=self.market if asset in ("BTC","ETH") else self.extra
                    await asyncio.to_thread(archived_history,asset,source.history(asset,limit=3600))
                except asyncio.CancelledError:raise
                except Exception:LOG.warning("Chart capture unavailable for %s",asset)
            await asyncio.sleep(60)
