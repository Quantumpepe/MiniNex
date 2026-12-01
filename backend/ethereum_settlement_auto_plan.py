"""Read-only automatic candidate preparation from the real owner wallet.

No broadcast, no remote policy modification, no live reservation. A legacy
Router02 grant cannot authorize the new bridge router or source chain.
"""
from decimal import Decimal, localcontext
import asyncio
import time
import psycopg
from psycopg.rows import dict_row
from fastapi import HTTPException

from .ethereum_settlement_plan import settlement_route, ethereum_buy_amount, ethereum_sell_amount, CROSS_COIN_CONTRACTS
from .ethereum_settlement_quote import get_ethereum_cross_evm_quote
from .ethereum_settlement_journal import load_quote, pending_bridge_order
from .ethereum_settlement_preflight import prepare_bridge_privy_request
from .shared_evm_central_runtime import audit_original_evm_coin, original_evm_coin_record
from .privy_wallet_verification import fetch_privy_user
from .privy_live_signer import _owned_eth_wallet
from .wallet_balances import _eth_rpc_call
from .multicoin_evm_balances import _read_chain, _WRAPPED_GROUPS
from .storage import _safe_did, _db_url, _ensure_schema
from .ethereum_settlement_policy_migration import migration_review
from .ethereum_settlement_funding import read_pending_ethereum_funding
from .shared_evm_policy_reference_rates import _price,fetch_evm_policy_reference_rates,derive_ethereum_settlement_atomic_caps


def exact_balance(entry,decimals):
    if not isinstance(entry,dict) or entry.get("status")!="verified":
        raise ValueError("Verified source balance unavailable")
    with localcontext() as ctx:
        ctx.prec=100
        value=Decimal(entry["balance"])*10**decimals
        if not value.is_finite() or value<0 or value!=value.to_integral_value():
            raise ValueError("Invalid balance atomics")
        return int(value)


async def read_cross_evm_funding(did,asset,stable,client):
    did=_safe_did(did)
    route=settlement_route(asset,"BUY",stable)
    if route["family"]!="CROSS_EVM":
        raise ValueError("Expected cross-EVM asset")
    user=await fetch_privy_user(did)
    owner=_owned_eth_wallet(user,did)
    wallet=owner["address"]
    if await _eth_rpc_call(client,"eth_chainId",[],1)!=1:
        raise ValueError("Wrong Ethereum RPC")
    token=route["settlement_contract"]
    balance,source=await asyncio.gather(
        _eth_rpc_call(client,"eth_call",[
            {"to":token,"data":"0x70a08231"+wallet[2:].lower().rjust(64,"0")},"latest"],2),
        _read_chain(client,"ARB_TOKENS" if asset=="ARB" else asset,wallet),
    )
    native=exact_balance(source.get(asset),18)
    wrapped=0
    if asset in _WRAPPED_GROUPS:
        symbol,_,_=_WRAPPED_GROUPS[asset]
        wrapped=exact_balance(source.get(symbol),18)
    return {"wallet_id":owner["wallet_id"],"wallet":wallet,
            "stable_atomic":str(balance),"coin_atomic":str(native+wrapped),
            "native_atomic":str(native),"wrapped_atomic":str(wrapped)}


async def prepare_cross_evm_auto_candidate(*,did,asset,side,stable,budget_revision,
        amount,client,now,budget_usd=None,session_started_at=None,allow_resize=True,ordinary_exit_review=None):
    """Prepare exact route for a server-originated signal; old consent is
    audited but never treated as the new policy's signing permission.

    The worker must supply an amount from the shared funding calculation and
    independently verified strategy-position ledger. No public API accepts it.
    """
    did=_safe_did(did)
    route=settlement_route(asset,side,stable)
    if route["family"]!="CROSS_EVM":
        raise ValueError("Expected cross-EVM settlement candidate")
    audit=await audit_original_evm_coin(did,asset)
    record=await asyncio.to_thread(original_evm_coin_record,did,asset)
    if (audit["current_user_budget_revision"]!=budget_revision
        or record["budget_revision"]!=budget_revision or record["stable"]!=stable
        or record["policy_sha256"]!=audit["remote_verified_policy_sha256"]
        or record["wallet_id"]!=audit["remote_verified_wallet_id"]
        or record["signer_id"]!=audit["remote_verified_signer_id"]):
        raise HTTPException(409,"Owner-approved coin budget changed")
    if asset=="AVAX":
        from .ethereum_stargate_staged_policy import STARGATE_STAGED_POLICY
        if record.get("scope",{}).get("settlement_policy")!=STARGATE_STAGED_POLICY or session_started_at is None:
            return {"asset":asset,"state":"AVAX_STAGED_OWNER_GRANT_REQUIRED","can_submit":False}
        from .ethereum_stargate_staged_worker import start_avax_staged_order
        return await start_avax_staged_order(did=did,side=side,stable=stable,
            budget_revision=budget_revision,amount=amount,client=client,budget_usd=budget_usd,record=record,
            session_started_at=session_started_at,signal_time=now,
            **({"ordinary_exit_review":ordinary_exit_review} if ordinary_exit_review is not None else {}))
    from .ethereum_across_staged_plan import STAGED_ACROSS_POLICY,STAGED_ACROSS_ASSETS
    if asset in STAGED_ACROSS_ASSETS and record.get("scope",{}).get("settlement_policy")==STAGED_ACROSS_POLICY:
        if session_started_at is None:
            return {"asset":asset,"state":"STAGED_SESSION_REQUIRED","can_submit":False}
        from .ethereum_across_staged_worker import start_across_staged_order
        return await start_across_staged_order(did=did,asset=asset,side=side,stable=stable,
            budget_revision=budget_revision,amount=amount,client=client,budget_usd=budget_usd,
            session_started_at=session_started_at,signal_time=now,
            **({"ordinary_exit_review":ordinary_exit_review} if ordinary_exit_review is not None else {}))
    from .shared_evm_consolidated_wallet_policy import DIRECT_SETTLEMENT_POLICY
    direct_scope=record.get("scope",{}).get("settlement_policy")==DIRECT_SETTLEMENT_POLICY
    quote=await get_ethereum_cross_evm_quote(did,route["source_asset"],route["destination_asset"],amount,
        strategy_sell=side=="SELL",prefer_direct=direct_scope)
    if not quote["restricted_calldata_verified"]:
        return {"asset":asset,"state":"ROUTE_INDICATIVE_ONLY","can_submit":False}
    persisted=await asyncio.to_thread(load_quote,did,quote["quote_id"])
    if persisted["wallet_address"]!=record["wallet_address"].lower():
        raise HTTPException(409,"Original wallet differs")
    if side=="SELL" and persisted["source_token"]!=CROSS_COIN_CONTRACTS[asset]:
        raise HTTPException(409,"Original strategy coin contract changed")
    review=migration_review(persisted,record,now=max(now,int(time.time())))
    plan=await prepare_bridge_privy_request(client,persisted,
        wallet_id=record["wallet_id"],now=max(now,int(time.time())),manual=True)
    caps=None
    if budget_usd is not None:
        prices=await fetch_evm_policy_reference_rates(asset,stable)
        caps=derive_ethereum_settlement_atomic_caps(asset=asset,stable=stable,
            budget_usd=budget_usd,snapshot=prices,now=int(time.time()))
    direct=direct_scope and review["migration_kind"]=="EXACT_DIRECT_QUOTE"
    if direct and session_started_at is not None:
        from .ethereum_settlement_auto_submit import (submit_direct_bridge_once,check_direct_bridge_scope,
            submit_direct_bridge_approval_once)
        check_direct_bridge_scope(persisted,record,now=int(time.time()))
        evidence=None; gas_usd=None; stable_usd=None; position_usd=None
        economics=None
        if ordinary_exit_review is not None:
            from .live_cross_route_economics import review_cross_strategy_route
            economics=await review_cross_strategy_route(
                did=did,client=client,record=record,asset=asset,side=side,stable=stable,
                atomic=int(persisted["input_atomic"]),mode=ordinary_exit_review["mode"],
                decision=ordinary_exit_review["decision"],
                maximum_input=ordinary_exit_review["maximum_input"],staged=False,
                prepared=(persisted,plan))
            if economics.get("allowed") is not True:
                if side=="BUY" and allow_resize and economics.get("resize"):
                    return await prepare_cross_evm_auto_candidate(did=did,asset=asset,side=side,stable=stable,
                        budget_revision=budget_revision,amount=economics["resize"],client=client,now=now,
                        budget_usd=budget_usd,session_started_at=session_started_at,allow_resize=False,
                        ordinary_exit_review=ordinary_exit_review)
                return {"asset":asset,"state":"WAIT","reason":economics["reason"],"can_submit":False}
        if side=="BUY":
            evidence=await read_cross_evm_funding(did,asset,stable,client)
            price_now=int(time.time())
            prices=await fetch_evm_policy_reference_rates(asset,stable)
            stable_usd=_price(prices,stable,price_now)
            with localcontext() as ctx:
                ctx.prec=100
                gas_usd=Decimal(plan["estimated_gas_atomic"]).scaleb(-18)*_price(prices,"ETH",price_now)
                if economics is not None:
                    gas_usd=Decimal(economics["estimated_complete_route_cost_usd"])
                position_usd=Decimal(evidence["coin_atomic"]).scaleb(-18)*_price(prices,asset,price_now)
            pending=await asyncio.to_thread(read_pending_ethereum_funding,did,asset=asset,stable=stable,stable_usd=stable_usd)
            available=ethereum_buy_amount(budget_usd=budget_usd,position_usd=position_usd,
                pending_coin_usd=pending["pending_coin_usd"],wallet_stable_atomic=evidence["stable_atomic"],
                pending_wallet_stable_atomic=pending["pending_wallet_stable_atomic"],stable_usd=stable_usd,
                estimated_cost_usd=gas_usd)
            if int(available["input_atomic"])<int(persisted["input_atomic"]):
                if allow_resize and int(available["input_atomic"])>0:
                    return await prepare_cross_evm_auto_candidate(did=did,asset=asset,side=side,stable=stable,
                        budget_revision=budget_revision,amount=available["input_amount"],client=client,now=now,
                        budget_usd=budget_usd,session_started_at=session_started_at,allow_resize=False,
                        **({"ordinary_exit_review":ordinary_exit_review} if ordinary_exit_review is not None else {}))
                return {"asset":asset,"state":"WAIT","reason":"COIN_BUDGET_INCLUDES_SOURCE_GAS","can_submit":False}
        submit=submit_direct_bridge_approval_once if plan.get("manual_approval") else submit_direct_bridge_once
        return await submit(did=did,quote=persisted,record=record,plan=plan,
            session_started_at=session_started_at,signal_time=now,client=client,
            funding=evidence,position_usd=position_usd,gas_usd=gas_usd,stable_usd=stable_usd)
    return {"asset":asset,"quote_id":quote["quote_id"],"side":side,
            "ethereum_policy_budget_preview":caps,
            "state":("BRIDGE_ALLOWANCE_REQUIRED" if direct and plan.get("manual_approval") else
                     "DIRECT_BRIDGE_SESSION_REQUIRED" if direct else "CROSS_CHAIN_POLICY_MIGRATION_REQUIRED"),
            "approval_needed":bool(plan.get("manual_approval")),
            "estimated_source_gas_atomic":plan["estimated_gas_atomic"],
            "gas_estimate_kind":plan["gas_estimate_kind"],
            "native_bridge_fee_atomic":plan["native_bridge_fee_atomic"],
            "minimum_output_atomic":persisted["minimum_output_atomic"],
            "input_atomic":persisted["input_atomic"],
            "owner_budget_revision":budget_revision,
            "policy_migration_kind":review["migration_kind"],
            "direct_quote_rule_sha256":review["direct_quote_rule_sha256"],
            "exact_combined_quote_rule_sha256":review["exact_combined_quote_rule_sha256"],
            "combined_route_provider":review["combined_route_provider"],
            "remote_data_equality_verified":False,
            "source_chain_id":route["source_chain_id"],
            "destination_chain_id":route["destination_chain_id"],
            "can_submit":False,"real_trade_sent":False}


async def plan_cross_evm_buy(*,did,asset,stable,budget_usd,estimated_cost_usd,client,now):
    """Single read-only candidate amount: real wallet, existing exposure,
    outstanding cross-engine claims and user-selected budget.

    The caller still needs a current owner-approved budget, atomic
    reservation and new scoped Privy policy before actual execution.
    """
    if await asyncio.to_thread(has_pending_bridge_order,did,asset):
        return {"input_atomic":"0","input_amount":"0","reason":"PREVIOUS_BRIDGE_ORDER_UNRESOLVED",
                "can_submit":False,"execution_authorized":False}
    evidence=await read_cross_evm_funding(did,asset,stable,client)
    prices=await fetch_evm_policy_reference_rates(asset,stable)
    coin_price=_price(prices,asset,now)
    stable_price=_price(prices,stable,now)
    pending=await asyncio.to_thread(read_pending_ethereum_funding,did,
        asset=asset,stable=stable,stable_usd=stable_price)
    with localcontext() as ctx:
        ctx.prec=100
        position=Decimal(evidence["coin_atomic"]).scaleb(-18)*coin_price
        result=ethereum_buy_amount(budget_usd=budget_usd,position_usd=position,
            pending_coin_usd=pending["pending_coin_usd"],
            wallet_stable_atomic=evidence["stable_atomic"],
            pending_wallet_stable_atomic=pending["pending_wallet_stable_atomic"],
            stable_usd=stable_price,estimated_cost_usd=estimated_cost_usd)
    return {**result,"asset":asset,"stable":stable,"settlement_chain_id":1,
            "pending_entries":pending["pending_entries"],"atomic_claimed":False,
            "execution_authorized":False}


def strategy_owned_bridge_position(rows):
    """Only settled automatic buys create strategy inventory. All subsequent
    settled sales reduce it conservatively; manual purchases do not add it."""
    position=0
    for row in rows:
        side=row["side"]
        value=Decimal(row["amount_atomic"])
        if not value.is_finite() or value<=0 or value!=value.to_integral_value():
            raise ValueError("Invalid finalized position amount")
        if side=="BUY":
            if row["automatic"] is True:
                position+=int(value)
        elif side=="SELL":
            position=max(0,position-int(value))
        else:
            raise ValueError("Invalid finalized position side")
    return position


def read_strategy_bridge_position(did,asset,wallet):
    did=_safe_did(did)
    db=_db_url();_ensure_schema(db)
    try:
        with psycopg.connect(db,connect_timeout=6) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                # Do not plan another order while either manual or automatic
                # settlement for this coin is still unresolved.
                if pending_bridge_order(cur,did,asset):
                    return None
                return strategy_bridge_position_locked(cur,did,asset,wallet)
    except psycopg.Error:
        raise HTTPException(503,"Original cross-chain position unavailable") from None


def strategy_bridge_position_locked(cur,did,asset,wallet):
    """Use the same original finalized inventory while claiming a SELL."""
    cur.execute("""SELECT q.side,
        CASE WHEN q.side='BUY' THEN f.received_atomic ELSE q.input_atomic END
            AS amount_atomic,
        EXISTS(SELECT 1 FROM mininex_ethereum_settlement_submissions s
            WHERE s.quote_id=q.quote_id AND s.privy_did=q.privy_did
              AND s.state='SUBMITTED' AND s.source_tx_hash=f.source_tx_hash)
            AS automatic
        FROM mininex_ethereum_settlement_finality f
        JOIN mininex_ethereum_settlement_quotes q ON q.quote_id=f.quote_id
        WHERE q.privy_did=%s AND f.privy_did=%s AND q.asset=%s
          AND q.wallet_address=%s AND f.outcome='FINALIZED'
        ORDER BY f.verified_at,q.quote_id""",(did,did,asset,wallet.lower()))
    return strategy_owned_bridge_position(cur.fetchall())


async def plan_cross_evm_sell(*,did,asset,stable,client):
    route=settlement_route(asset,"SELL",stable)
    if route["family"]!="CROSS_EVM":
        raise ValueError("Expected cross-EVM asset")
    did=_safe_did(did)
    owner=_owned_eth_wallet(await fetch_privy_user(did),did)
    wallet=owner["address"]
    owned=await asyncio.to_thread(read_strategy_bridge_position,did,asset,wallet)
    if owned is None:
        return {"input_atomic":"0","reason":"PREVIOUS_BRIDGE_ORDER_UNRESOLVED"}
    if owned==0:
        return {"input_atomic":"0","reason":"ETHEREUM_SETTLEMENT_SELL_POSITION_REQUIRED"}
    # Automatic bridge BUYs credit the registered ERC20/wrapped coin. Never
    # sell unrelated native gas holdings or wrap them to replace a missing lot.
    source=await _read_chain(client,"ARB_TOKENS" if asset=="ARB" else asset,wallet)
    symbol=_WRAPPED_GROUPS[asset][0] if asset in _WRAPPED_GROUPS else asset
    balance=exact_balance(source.get(symbol),18)
    result=ethereum_sell_amount(asset=asset,wallet_coin_atomic=balance,
        owned_position_atomic=owned,pending_sell_atomic=0)
    return {**result,"reason":"NO_VERIFIED_STRATEGY_COIN_BALANCE",
            "settlement_chain_id":1,"execution_authorized":False}



def has_pending_bridge_order(did,asset):
    did=_safe_did(did)
    db=_db_url();_ensure_schema(db)
    try:
        with psycopg.connect(db,connect_timeout=6) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                return pending_bridge_order(cur,did,asset)
    except psycopg.Error:
        raise HTTPException(503,"Pending bridge order unavailable") from None
