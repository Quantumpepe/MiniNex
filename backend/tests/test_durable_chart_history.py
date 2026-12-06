import os
import time
import uuid
from decimal import Decimal
import pytest
import psycopg
from backend import market_chart_archive as archive
from backend import portfolio_history as history
from backend.storage import SCHEMA


def test_chart_merge_keeps_day_endpoints_and_rejects_invalid_quotes():
    now=100000
    points=[{"timestamp":now-86400+i*10,"price_usdt":1+i} for i in range(8641)]
    result=archive.merge_points(points,[{"timestamp":now+1,"price_usdt":2},{"timestamp":now,"price_usdt":0}],now=now)
    assert len(result)==3600
    assert result[0]==points[0] and result[-1]==points[-1]
    assert archive.merge_points([{"timestamp":now,"price_usdt":True}],now=now)==[]


@pytest.mark.skipif(not os.getenv("MININEX_TEST_POSTGRES_DSN"),reason="Only ephemeral CI PostgreSQL may run")
def test_database_history_survives_restart_and_pages_all_owner_points(monkeypatch):
    dsn=os.environ["MININEX_TEST_POSTGRES_DSN"]
    with psycopg.connect(dsn) as conn:
        for sql in SCHEMA:conn.execute(sql)
    for module in (history,archive):
        monkeypatch.setattr(module,"_db_url",lambda:dsn)
        monkeypatch.setattr(module,"_ensure_schema",lambda _:None)
    did="did:privy:durable_"+uuid.uuid4().hex
    now=int(time.time()*1000)
    old=now-90*86400000
    try:
        history._save(did,old,(Decimal("12"),"BTC:full"))
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.executemany("INSERT INTO mininex_portfolio_observations(privy_did,at_ms,value_usd,coverage) VALUES (%s,%s,13,'BTC:full')",[(did,old+i*1000) for i in range(1,2602)])
        history._save(did,now,(Decimal("15"),"BTC:full"))
        before=None;points=[]
        while True:
            page=history.read_portfolio_history(did,before_ms=before,limit=1000)
            points.extend(page["points"])
            before=page["next_before"]
            if before is None:break
        assert len(points)==2603 and len({p["at"] for p in points})==2603
        assert min(p["at"] for p in points)==old
        assert history.read_portfolio_history(did+"other")["points"]==[]
        assert history.read_portfolio_history(did,after_ms=old+2601*1000)["points"]==[{"at":now,"value":15.0,"coverage":"BTC:full"}]
        archive._CACHE.clear();archive._SAVED.clear()
        row={"timestamp":(now-10000)/1000,"price_usdt":123.45}
        archive.archived_history("BTC",[row])
        archive._CACHE.clear();archive._SAVED.clear()
        restored=archive.archived_history("BTC",[])
        assert row in restored
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute("DELETE FROM mininex_portfolio_observations WHERE privy_did=%s",(did,))
            conn.execute("DELETE FROM mininex_portfolio_schedule WHERE privy_did=%s",(did,))
            conn.execute("DELETE FROM mininex_accounts WHERE privy_did=%s",(did,))
        archive._CACHE.clear();archive._SAVED.clear()
