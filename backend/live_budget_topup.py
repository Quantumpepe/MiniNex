"""Owner-requested additive LIVE budget, pending until independently verified Privy scope.

No orders, transfers, signer changes or automatic spending authority here.
A pending increase is durable and cannot be submitted a second time.
"""
from decimal import Decimal
import psycopg
from psycopg.rows import dict_row
from fastapi import HTTPException
from .storage import _db_url,_ensure_schema,_safe_did
from .shared_evm_wallet_policy_prepare import _locked_selected_budget
from .shared_evm_auto_sessions import _require_asset
from .ethereum_settlement_journal import pending_bridge_order

MAX=9007199254740991

def _money(value):
    try:
        if isinstance(value,bool):
            raise ValueError()
        n=Decimal(str(value))
        if not n.is_finite() or not 0<n<=MAX:
            raise ValueError()
        return n
    except (ValueError,ArithmeticError,TypeError):
        raise HTTPException(422,"Invalid budget amount") from None

def _guard_pending(cur,did,asset):
    if pending_bridge_order(cur,did,asset):
        raise HTTPException(409,"Current bridge order must finish first")
    for table,column,states in (
        ("mininex_live_evm_router_approval_sends","status",("SENDING","SUBMITTED","RECONCILIATION_REQUIRED")),
        ("mininex_live_evm_auto_broadcasts","status",("SENDING","SUBMITTED","RECONCILIATION_REQUIRED")),
        ("mininex_live_evm_native_sell_intents","status",("SENDING","SUBMITTED","RECONCILIATION_REQUIRED")),
        ("mininex_live_evm_native_auto_steps","status",("SENDING","SUBMITTED","RECONCILIATION_REQUIRED")),
        ("mininex_live_evm_budget_reservations","state",("RESERVED","SENDING","SUBMITTED","RECONCILIATION_REQUIRED")),
    ):
        cur.execute(f"SELECT 1 FROM {table} WHERE privy_did=%s AND asset=%s AND {column}=ANY(%s) LIMIT 1",
                    (did,asset,list(states)))
        if cur.fetchone() is not None:
            raise HTTPException(409,"Current order must finish first")
    if asset=="ETH":
        cur.execute("""SELECT 1 FROM mininex_live_evm_native_sell_intents n
            LEFT JOIN mininex_live_evm_completed_native_cycles c
            ON c.privy_did=n.privy_did AND c.asset=n.asset AND c.intent_key=n.intent_key
            WHERE n.privy_did=%s AND n.asset='ETH' AND n.status='FINALIZED_SUCCESS'
            AND c.intent_key IS NULL LIMIT 1""",(did,))
        if cur.fetchone() is not None:
            raise HTTPException(409,"Current native conversion must finish first")
        cur.execute("""SELECT 1 FROM mininex_live_evm_auto_broadcasts b
            LEFT JOIN mininex_live_evm_completed_native_cycles c
            ON c.privy_did=b.privy_did AND c.asset=b.asset AND c.intent_key=b.intent_key
            WHERE b.privy_did=%s AND b.asset='ETH' AND b.side='BUY'
            AND b.status='FINALIZED_SUCCESS' AND c.intent_key IS NULL LIMIT 1""",(did,))
        if cur.fetchone() is not None:
            raise HTTPException(409,"Current native conversion must finish first")

def _pending(cur,did,asset):
    cur.execute("""SELECT previous_budget,target_budget,old_revision,target_revision
        FROM mininex_live_budget_topups WHERE privy_did=%s AND asset=%s FOR UPDATE""",(did,asset))
    return cur.fetchone()

def _locked(cur,did,asset):
    cur.execute("SELECT privy_did FROM mininex_accounts WHERE privy_did=%s FOR UPDATE",(did,))
    if cur.fetchone() is None:
        raise HTTPException(409,"Original account unavailable")
    cur.execute("""SELECT wallet_address,status,scopes_json,revisions_json
        FROM mininex_live_evm_wallet_policy_grants WHERE privy_did=%s FOR UPDATE""",(did,))
    grant=cur.fetchone()
    cur.execute("""SELECT status,stable,wallet_address,budget_revision,started_by_owner_at
        FROM mininex_live_evm_auto_sessions WHERE privy_did=%s AND asset=%s FOR UPDATE""",(did,asset))
    return grant,cur.fetchone()

def _view(cur,did,asset,grant,session):
    if not session or session["status"] not in ("ACTIVE","PAUSED","EXIT_PENDING"):
        return {"asset":asset,"status":"NOT_AVAILABLE"}
    pending=_pending(cur,did,asset)
    if pending:
        return {"asset":asset,"status":"APPROVAL_REQUIRED","stable":session["stable"],
                "budget_usd":str(pending["previous_budget"]),"target_budget_usd":str(pending["target_budget"]),
                "target_revision":pending["target_revision"]}
    if (session["status"]=="EXIT_PENDING" or not grant or grant["status"]!="GRANT_VERIFIED"
            or grant["wallet_address"]!=session["wallet_address"]
            or grant["revisions_json"].get(asset)!=session["budget_revision"]
            or grant["scopes_json"].get(asset,{}).get("stable")!=session["stable"]):
        return {"asset":asset,"status":"NOT_AVAILABLE"}
    try:
        amount,rev=_locked_selected_budget(cur,did=did,asset=asset,stable=session["stable"],
                                           expected_revision=session["budget_revision"])
    except HTTPException:
        return {"asset":asset,"status":"NOT_AVAILABLE"}
    return {"asset":asset,"status":"READY","stable":session["stable"],"budget_usd":str(amount),
            "revision":rev}

def prepare_locked(cur,*,did,asset,additional_usd,expected_budget_usd,expected_revision):
    if type(additional_usd) is not int or not 0<additional_usd<=MAX or type(expected_revision) is not int:
        raise HTTPException(422,"Positive additional capital required")
    expected=_money(expected_budget_usd)
    grant,session=_locked(cur,did,asset)
    view=_view(cur,did,asset,grant,session)
    if view["status"]!="READY" or view["revision"]!=expected_revision or _money(view["budget_usd"])!=expected:
        raise HTTPException(409,"Budget changed; refresh before adding capital")
    _guard_pending(cur,did,asset)
    target=expected+Decimal(additional_usd)
    if target>MAX:
        raise HTTPException(422,"Budget not representable")
    old=expected_revision
    if asset in ("BTC","ETH"):
        from .live_eth_controls import validate_limits
        cap,order,daily=validate_limits(str(target),str(target),str(target))
        table="mininex_live_btc_limits" if asset=="BTC" else "mininex_live_eth_limits"
        cur.execute(f"""UPDATE {table} SET planned_capital_usd=%s,max_order_usd=%s,
            max_daily_turnover_usd=%s,trading_paused=TRUE,revision=revision+1,updated_at=now()
            WHERE privy_did=%s AND revision=%s RETURNING revision""",(cap,order,daily,did,old))
    else:
        cur.execute("""UPDATE mininex_extra_coin_preferences SET budget_usd=%s,
            revision=revision+1,updated_at=now()
            WHERE privy_did=%s AND asset=%s AND revision=%s RETURNING revision""",(int(target),did,asset,old))
    revised=cur.fetchone()
    if not revised or revised["revision"]!=old+1:
        raise HTTPException(409,"Budget changed")
    cur.execute("""INSERT INTO mininex_live_budget_topups
        (privy_did,asset,previous_budget,target_budget,old_revision,target_revision)
        VALUES (%s,%s,%s,%s,%s,%s)""",(did,asset,expected,target,old,old+1))
    return {"asset":asset,"status":"APPROVAL_REQUIRED","stable":session["stable"],
            "budget_usd":str(expected),"target_budget_usd":str(target),"target_revision":old+1}

def finish_locked(cur,*,did,claim):
    """Called in the same transaction as verified Privy grant promotion."""
    asset=claim["new_coin"]
    pending=_pending(cur,did,asset)
    if not pending:
        return
    revision=claim["target_revisions_json"][asset]
    if revision!=pending["target_revision"]:
        raise HTTPException(409,"Pending budget approval revision changed")
    scope=claim["target_scopes_json"][asset]
    cur.execute("""UPDATE mininex_live_evm_auto_sessions SET budget_revision=%s,updated_at=now()
        WHERE privy_did=%s AND asset=%s AND budget_revision=%s AND stable=%s
        AND wallet_address=%s AND status IN ('ACTIVE','PAUSED','EXIT_PENDING') RETURNING status""",
        (revision,did,asset,pending["old_revision"],scope["stable"],claim["wallet_address"]))
    # If the owner explicitly stopped/exited in the meantime, never restart.
    cur.fetchone()
    cur.execute("DELETE FROM mininex_live_budget_topups WHERE privy_did=%s AND asset=%s AND target_revision=%s",
                (did,asset,revision))

def access(did,asset,*,additional_usd=None,expected_budget_usd=None,expected_revision=None):
    did=_safe_did(did);asset=_require_asset(asset)
    try:
        url=_db_url();_ensure_schema(url)
        with psycopg.connect(url,connect_timeout=6) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                if additional_usd is None:
                    grant,session=_locked(cur,did,asset)
                    return _view(cur,did,asset,grant,session)
                return prepare_locked(cur,did=did,asset=asset,additional_usd=additional_usd,
                    expected_budget_usd=expected_budget_usd,expected_revision=expected_revision)
    except psycopg.Error:
        raise HTTPException(503,"LIVE budget update unavailable") from None
