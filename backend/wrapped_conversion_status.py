"""Read-only, owner-scoped interference check for manual native withdrawals.

This is a status snapshot, never a reservation, signing permission or execution.
Read all relevant pending rows rather than interpreting a paginated trade history.
"""
import psycopg
from fastapi import HTTPException
from .storage import _db_url, _ensure_schema, _safe_did


def conversion_checks(did, asset):
    if asset not in ('ETH', 'BNB', 'POL', 'AVAX'):
        raise HTTPException(404, 'Unsupported wrapped conversion')
    # Native ETH also pays gas for every Ethereum-settled strategy.
    scope = "privy_did=%s" if asset == 'ETH' else "privy_did=%s AND asset=%s"
    args = (did,) if asset == 'ETH' else (did, asset)
    checks = [
        (f"SELECT EXISTS(SELECT 1 FROM mininex_live_evm_auto_sessions WHERE {scope} AND status IN ('ACTIVE','EXIT_PENDING'))", args),
        (f"SELECT EXISTS(SELECT 1 FROM mininex_live_evm_budget_reservations WHERE {scope} AND state IN ('RESERVED','SENDING','SUBMITTED','RECONCILIATION_REQUIRED'))", args),
    ]
    for table in ('mininex_live_evm_auto_broadcasts', 'mininex_live_evm_router_approval_sends',
                  'mininex_live_evm_native_sell_intents', 'mininex_live_evm_native_auto_steps'):
        checks.append((f"SELECT EXISTS(SELECT 1 FROM {table} WHERE {scope} AND status IN ('SENDING','SUBMITTED','RECONCILIATION_REQUIRED'))", args))
    if asset in ('BNB', 'POL', 'ETH'):
        checks.append((f"SELECT EXISTS(SELECT 1 FROM mininex_across_staged_orders WHERE {scope} AND state='OPEN')", args))
    if asset in ('AVAX', 'ETH'):
        checks.append(("SELECT EXISTS(SELECT 1 FROM mininex_avax_staged_orders WHERE privy_did=%s AND state='OPEN')", (did,)))
    quote_scope = 'q.privy_did=%s' if asset == 'ETH' else 'q.privy_did=%s AND q.asset=%s'
    checks.append((f"""SELECT EXISTS(SELECT 1 FROM mininex_ethereum_settlement_submissions s
        JOIN mininex_ethereum_settlement_quotes q ON q.quote_id=s.quote_id AND q.privy_did=s.privy_did
        WHERE {quote_scope} AND NOT EXISTS(
          SELECT 1 FROM mininex_ethereum_settlement_finality f
          WHERE f.quote_id=s.quote_id AND f.privy_did=s.privy_did))""", args))
    if asset == 'ETH':
        checks.extend([
            ("SELECT EXISTS(SELECT 1 FROM mininex_live_order_intents WHERE privy_did=%s AND asset='ETH' AND state IN ('RESERVED','SENDING','SUBMITTED','RECONCILIATION_REQUIRED','REORG_PENDING'))", (did,)),
            ("SELECT EXISTS(SELECT 1 FROM mininex_live_eth_auto_sessions WHERE privy_did=%s AND status='ACTIVE')", (did,)),
            ("SELECT EXISTS(SELECT 1 FROM mininex_live_eth_auto_native_steps WHERE privy_did=%s AND status IN ('SENDING','SUBMITTED','RECONCILIATION_REQUIRED'))", (did,)),
        ])
    return checks


def get_wrapped_conversion_status(did, *, asset):
    did = _safe_did(did)
    checks = conversion_checks(did, asset)
    try:
        url = _db_url()
        _ensure_schema(url)
        with psycopg.connect(url, connect_timeout=6) as conn:
            with conn.cursor() as cur:
                # A consistent read snapshot; no locks, mutations or wallet operations.
                cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                blocked = False
                for query, args in checks:
                    cur.execute(query, args)
                    row = cur.fetchone()
                    if not row or type(row[0]) is not bool:
                        raise HTTPException(503, 'Conversion status unavailable')
                    blocked = blocked or row[0]
    except psycopg.Error:
        raise HTTPException(503, 'Conversion status unavailable') from None
    return {'mode': 'OWNER_WRAPPED_CONVERSION_STATUS_ONLY', 'asset': asset,
            'trading_or_orders_active': blocked, 'signing_authorized': False}
