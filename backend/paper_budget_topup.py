"""Explicit additive virtual funding, separate from saved trade preferences."""
from decimal import Decimal
import time

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi import HTTPException

from .storage import _db_url,_ensure_schema,_safe_did
from .user_paper import _restore,_reconcile_virtual_budget,_session_data,_trades,_paper_state_with_runtime
from .extra_paper import valid_asset,_present,_trades as extra_trades

MAX=9007199254740991

def topup_locked(cur,*,did,asset,additional_usd,expected_budget_usd):
    if type(additional_usd) is not int or not 0<additional_usd<=MAX:
        raise HTTPException(422,"Positive additional capital required")
    if type(expected_budget_usd) is not int or not 0<=expected_budget_usd<=MAX:
        raise HTTPException(422,"Invalid previous budget")
    base=asset in ("BTC","ETH")
    if not base:
        valid_asset(asset)
    table="mininex_user_paper_sessions" if base else "mininex_extra_paper_sessions"
    cur.execute(f"SELECT * FROM {table} WHERE privy_did=%s AND asset=%s FOR UPDATE",(did,asset))
    row=cur.fetchone()
    if not row or row["status"] not in ("ACTIVE","PAUSED"):
        raise HTTPException(409,"No existing simulation")
    previous=Decimal(row["initial_demo_cash"])
    if previous!=Decimal(expected_budget_usd):
        raise HTTPException(409,"Budget changed; refresh before adding capital")
    target=previous+Decimal(additional_usd)
    if target>MAX:
        raise HTTPException(422,"Budget not representable")
    p=_restore(asset,row["settlement"],row["state_json"],previous)
    if not _reconcile_virtual_budget(p,previous,target):
        raise HTTPException(409,"Cannot add virtual capital")
    state=_paper_state_with_runtime(p,row["state_json"],time.time(),active=row["status"]=="ACTIVE")
    if base:
        state["explicit_paper_budget"]=True
    cur.execute(f"""UPDATE {table}
        SET initial_demo_cash=%s,state_json=%s,revision=revision+1,updated_at=now()
        WHERE privy_did=%s AND asset=%s RETURNING *""",(target,Jsonb(state),did,asset))
    updated=cur.fetchone()
    if base:
        return _session_data(updated,_trades(cur,did,asset))
    return _present(asset,updated,extra_trades(cur,did,asset))

def topup(did,asset,additional_usd,expected_budget_usd):
    did=_safe_did(did)
    try:
        url=_db_url();_ensure_schema(url)
        with psycopg.connect(url,connect_timeout=6) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                return topup_locked(cur,did=did,asset=asset,additional_usd=additional_usd,
                                    expected_budget_usd=expected_budget_usd)
    except psycopg.Error:
        raise HTTPException(503,"Cannot add virtual capital") from None
