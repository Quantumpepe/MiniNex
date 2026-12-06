"""Single-quote, single-reservation orchestration for consented EVM BUY/SELL.

This is an INTERNAL strategy entry point, not a public API or an automatic
scheduler. A future user-started worker must supply immutable strategy IDs,
immutable event IDs and the owner's selected coin settings.

One fresh on-chain quote is used for both the independent capital reservation
and the final Privy transaction. A pre-claim failure cancels only a never-sent
reservation; any SENDING/unknown outcome is NEVER retried or released.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from decimal import Decimal,ROUND_CEILING

import httpx
from fastapi import HTTPException

from .live_orders import valid_order_key
from .shared_evm_swap_receipts import _pair
from .shared_evm_swap_preparation import prepare_owner_evm_swap
from .shared_evm_auto_preflight import inspect_evm_exact_swap
from .shared_evm_policy_reference_rates import (
    _price,fetch_evm_policy_reference_rates,
)
from .live_eth_quotes import _quantity
from .shared_evm_privy_order_submit import (
    _fingerprint_prepared_quote,submit_internal_privy_evm_order,
)
from .shared_evm_coin_budget_reserve import (
    reserve_internal_evm_coin_budget,
    cancel_internal_unsubmitted_evm_reservation,
)
from .storage import _safe_did

LOG=logging.getLogger("mininex.evm_approved_signal")
_ASSETS=frozenset(("ETH","BNB","POL","AVAX","LINK","QNT","UNI","ARB","BTC","XRP","SOL","TRX"))
_SIGNAL_REF=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$")


def derive_evm_strategy_signal_key(
    *,did:str,asset:str,side:str,stable:str,
    strategy_run_id:str,signal_event_id:str,
)->str:
    """One durable order key per server-originated strategy event.

    Requoting or changing an event's trade terms cannot produce a new key
    and circumvent the unique original-signal reservation. The run/event
    identifiers are internal worker provenance, never client input.
    """
    did=_safe_did(did)
    if (type(asset) is not str or asset not in _ASSETS
            or type(strategy_run_id) is not str
            or not _SIGNAL_REF.fullmatch(strategy_run_id)
            or type(signal_event_id) is not str
            or not _SIGNAL_REF.fullmatch(signal_event_id)):
        raise ValueError("Untrusted server strategy event provenance")
    pair=_pair(asset,stable,side)
    material=json.dumps(
        [did,asset,pair["chain_id"],strategy_run_id,signal_event_id],
        separators=(",",":"),ensure_ascii=True,
    ).encode("ascii")
    return valid_order_key("sig_"+hashlib.sha256(material).hexdigest()[:60])


def verified_evm_quote_usd_notional(
    *,prepared:dict,asset:str,side:str,stable:str,amount:str,
    prices:dict,now:int,
)->str:
    """Reserve the genuine source-token value, never caller-supplied USD.

    BUY: exact stablecoin input x fresh USD reference.
    SELL: exact coin input x fresh USD reference. The quote's minimum
    output is not an honest measure of an already-held coin position.
    Rounded UP to the database's six USD decimal places.
    """
    pair=_pair(asset,stable,side)
    if (type(prepared) is not dict
            or prepared.get("asset")!=asset
            or prepared.get("side")!=side
            or prepared.get("stable")!=stable
            or prepared.get("chain_id")!=pair["chain_id"]
            or prepared.get("network")!=pair["network"]
            or prepared.get("input_amount")!=amount
            or prepared.get("source_token_address")!=pair["source_token"]
            or prepared.get("output_token_address")!=pair["output_token"]
            or type(prepared.get("wallet_address")) is not str
            or type(now) is not int or now<=0):
        raise ValueError("Verified EVM quote and event terms differ")
    tx=prepared.get("unsigned_transaction")
    if type(tx) is not dict or type(tx.get("data")) is not str:
        raise ValueError("Missing verified EVM calldata")
    data=tx["data"]
    try:
        if asset in ("BTC","XRP","SOL","TRX"):
            from .ethereum_wrapped_spot_policy import decode_wrapped_spot_amounts
            units,minimum=decode_wrapped_spot_amounts(data,asset=asset,stable=stable,
                                      side=side,wallet=prepared["wallet_address"])
            input_atomic,min_out_atomic=str(units),str(minimum)
        else:
            if not data.startswith("0x04e45aaf") or len(data)!=2+8+7*64:
                raise ValueError("Invalid original V3 Router02 calldata")
            input_atomic=str(int(data[10+4*64:10+5*64],16))
            min_out_atomic=str(int(data[10+5*64:10+6*64],16))
        _,requested_atomic=_quantity(amount,pair["source_decimals"])
        if input_atomic!=str(requested_atomic):
            raise ValueError("Signal quantity differs from actual DEX swap")
        inspect_evm_exact_swap(
            tx,asset=asset,wallet=prepared["wallet_address"],
            side=side,stable=stable,input_atomic=input_atomic,
            minimum_output_atomic=min_out_atomic)
        price=_price(prices,stable if side=="BUY" else asset,now)
        notional=(Decimal(input_atomic)
                  / (Decimal(10)**pair["source_decimals"])
                  *price).quantize(Decimal("0.000001"),rounding=ROUND_CEILING)
        if notional<=0 or notional>=Decimal("1e22"):
            raise ValueError("Invalid positive USD reservation")
        return format(notional,"f")
    except (KeyError,TypeError,ValueError,ArithmeticError):
        raise ValueError("EVM amount or current USD reference unverified") from None


from .live_owner_coordination import coordinate_owner


@coordinate_owner
async def execute_internal_evm_strategy_signal(
    *,did:str,asset:str,strategy_run_id:str,signal_event_id:str,
    side:str,stable:str,amount:str,budget_revision:int,
    client:httpx.AsyncClient,
    central:bool=False,
    ordinary_exit_review:dict|None=None,
)->dict:
    """Process a single server-originated strategy event without requoting.

    No HTTP endpoint invokes this function. Fresh Privy rules, signed
    consent, a started LIVE session, a current owner quote and a durable
    original signal reservation are rechecked before every actual send.
    """
    did=_safe_did(did)
    if (asset not in _ASSETS
            or (asset in ("BTC","XRP","SOL","TRX") and not central)
            or side not in ("BUY","SELL")
            or type(amount) is not str
            or type(budget_revision) is not int or budget_revision<1
            or type(client) is not httpx.AsyncClient):
        raise ValueError("Untrusted internal EVM strategy signal")
    key=derive_evm_strategy_signal_key(
        did=did,asset=asset,side=side,stable=stable,
        strategy_run_id=strategy_run_id,signal_event_id=signal_event_id)

    report=None
    if ordinary_exit_review is not None:
        from .live_direct_token_exit_review import ASSETS, WRAPPED_ASSETS
        if (asset not in ASSETS|{"ETH"}
                or (asset=="ETH" and side!="BUY")
                or ordinary_exit_review.get("mode") not in ("LONG","AUTO","SPOT_SHORT")
                or type(ordinary_exit_review.get("decision")) is not dict):
            raise ValueError("Invalid direct-token strategy review context")
        # Reconcile history before requesting the short-lived swap quote.
        if side=="SELL" or ordinary_exit_review["mode"]=="SPOT_SHORT":
            try:
                if asset in WRAPPED_ASSETS or asset=="ETH":
                    import asyncio
                    from .live_position_economics import read_strategy_position_economics
                    report=await asyncio.to_thread(read_strategy_position_economics,
                        did,asset=asset,family="ETHEREUM" if asset=="ETH" else "WRAPPED_SPOT",
                        wallet=ordinary_exit_review["wallet"].lower(),
                        quantity=amount if side=="SELL" else None)
                else:
                    from .shared_evm_token_net_reconciliation import read_owner_erc20_verified_realized_net
                    report=await read_owner_erc20_verified_realized_net(
                        did=did,asset=asset,client=client)
            except (ValueError,HTTPException,httpx.HTTPError,KeyError,TypeError,ArithmeticError):
                return {"asset":asset,"state":"WAIT","reason":"LIVE_FIFO_COST_UNVERIFIED"}

    original_amount=amount
    for attempt in range(2):
        prepared=await prepare_owner_evm_swap(
            did,asset=asset,side=side,stable=stable,amount=amount)
        quote_sha=_fingerprint_prepared_quote(prepared)
        rates=await fetch_evm_policy_reference_rates(asset,stable)
        amount_usd=verified_evm_quote_usd_notional(
            prepared=prepared,asset=asset,side=side,stable=stable,
            amount=amount,prices=rates,now=int(time.time()))
        if ordinary_exit_review is not None:
            from .live_direct_token_exit_review import review_direct_token_exit, review_direct_token_rebuy
            try:
                if side=="SELL":
                    review=await review_direct_token_exit(
                        report=report,prepared=prepared,asset=asset,stable=stable,
                        amount=amount,rates=rates,mode=ordinary_exit_review["mode"],
                        decision=ordinary_exit_review["decision"],client=client,did=did)
                    if review.get("allow_ordinary_sell") is not True:
                        return {"asset":asset,"state":"WAIT","reason":review["reason"]}
                else:
                    if asset=="ETH":
                        from .live_eth_route_economics import review_eth_native_buy
                        review=await review_eth_native_buy(
                            report=report,prepared=prepared,stable=stable,
                            amount=amount,rates=rates,client=client,
                            mode=ordinary_exit_review["mode"],decision=ordinary_exit_review["decision"],
                            maximum_input=original_amount)
                    else:
                        review=await review_direct_token_rebuy(
                            report=report,prepared=prepared,asset=asset,stable=stable,
                            amount=amount,rates=rates,client=client,
                            mode=ordinary_exit_review["mode"],
                            maximum_input_amount=original_amount)
                    if review.get("allowed") is not True:
                        if attempt==0 and review.get("resize"):
                            amount=review["resize"]
                            continue
                        return {"asset":asset,"state":"WAIT","reason":review["reason"]}
                if _fingerprint_prepared_quote(prepared)!=quote_sha:
                    raise ValueError("Reviewed quote changed")
            except (ValueError,HTTPException,httpx.HTTPError,KeyError,TypeError,ArithmeticError):
                return {"asset":asset,"state":"WAIT","reason":"LIVE_EXIT_COST_UNVERIFIED" if side=="SELL" else "LIVE_REBUY_COST_UNVERIFIED"}
        break
    funding={}
    if side=="BUY" and asset in ("ETH","LINK","QNT","UNI","BTC","XRP","SOL","TRX"):
        try:
            balance=prepared["source_balance_atomic"]
            if type(balance) is not str or not balance.isascii() or not balance.isdecimal():
                raise ValueError("Original Ethereum token balance missing")
            _,atomic=_quantity(amount,6)
            funding={"ethereum_funding":{
                "input_atomic":int(atomic),"balance_atomic":int(balance),
                "stable_usd":_price(rates,stable,int(time.time()))}}
        except (ValueError,TypeError,KeyError,ArithmeticError):
            raise HTTPException(409,"Verified Ethereum funding unavailable") from None
    # Reserve ONLY the owner's chosen per-coin budget, using the amount
    # derived from this exact DEX calldata and current USD market reference.
    reserve_internal_evm_coin_budget(
        did=did,asset=asset,intent_key=key,side=side,stable=stable,
        amount_usd=amount_usd,quote_sha256=quote_sha,
        expected_revision=budget_revision,
        **funding,**({"central":True} if central else {}))
    try:
        return await submit_internal_privy_evm_order(
            did=did,asset=asset,intent_key=key,side=side,
            stable=stable,amount=amount,
            budget_revision=budget_revision,client=client,
            prepared_quote=prepared,
            **({"central":True} if central else {}))
    except BaseException:
        # Release only if the order has NEVER been durably claimed as
        # SENDING. Cancellation and claim both lock the same owner row.
        # Cancellation failure must not trigger another Privy POST.
        try:
            cancel_internal_unsubmitted_evm_reservation(
                did=did,asset=asset,intent_key=key,
                quote_sha256=quote_sha)
        except Exception:
            LOG.exception("EVM original strategy reservation needs reconciliation")
        raise
