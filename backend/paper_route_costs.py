"""Shared indicative PAPER route estimates; no owner wallets or executable quotes.

A single refresh covers all users. Use actual current network gas prices and
USD references for a conservative gas-unit model of each central route.
Venue/bridge friction and future transaction gas units remain assumptions.
Historical replay deliberately retains its original deterministic model.
"""
import asyncio
import logging
import math
import time
from threading import Lock

from .auto_engine import PaperCosts
from .ethereum_settlement_status import _rpc_url
from .shared_evm_swap_receipts import _receipt_rpc
from .shared_evm_policy_reference_rates import _price
from .coingecko_reference import spot_references
from .alternative_usd_reference import fetch_verified_references
from .realized_net_accounting import NATIVE_GAS

LOG=logging.getLogger("mininex.paper_route_costs")
# Per-trade planning gas units by network; includes provision for finite
# approval and (ETH) wrap/unwrap, or both source and destination bridge legs.
_GAS_UNITS={
    "BTC":{1:200_000},"ETH":{1:260_000},
    "LINK":{1:200_000},"QNT":{1:200_000},"UNI":{1:200_000},
    "SOL":{1:260_000},"XRP":{1:260_000},"TRX":{1:230_000},
    "BNB":{1:420_000,56:320_000},"POL":{1:420_000,137:320_000},
    "ARB":{1:420_000,42161:320_000},"AVAX":{1:620_000,43114:620_000},
}
# Indicative percentages, not current pool quotes: direct V3 route may vary;
# XRP two hops include its known 1% pool; cross-chain includes bridge spread.
_VENUE={"BTC":0.05,"ETH":0.30,"LINK":0.30,"QNT":0.30,"UNI":0.30,
        "SOL":0.35,"XRP":1.05,"TRX":0.60,
        "BNB":0.50,"POL":0.50,"ARB":0.50,"AVAX":0.50}
_LOCK=Lock()
_CACHE={}
_LAST_ATTEMPT=0.0
_MAX_AGE=180.0


def costs_for(asset, *, now=None):
    now=time.time() if now is None else now
    with _LOCK:
        row=_CACHE.get(asset)
    if row is None or not 0<=now-row[0]<=_MAX_AGE:
        return PaperCosts()
    return row[1]


def build_estimates(*, gas_prices, native_usd, now):
    result={}
    for asset,chains in _GAS_UNITS.items():
        if any(c not in gas_prices or c not in native_usd for c in chains):
            continue
        # Current gas price times explicit modeled route gas units.
        network=sum(gas_prices[c]*units/10**18*native_usd[c] for c,units in chains.items())*1.25
        # Stargate messaging cost is not known without a specific quote.
        # Include a clearly modeled $1.00 reserve in PAPER only.
        if asset=="AVAX":
            network+=1.0
        if not math.isfinite(network) or network<=0:
            continue
        result[asset]=(now,PaperCosts(
            venue_fee_pct=_VENUE[asset],spread_pct=0.05,slippage_pct=0.50,
            btc_network_usd=network,eth_network_usd=network,
            pricing_basis="PAPER ROUTE MODEL: CURRENT GAS PRICE; ESTIMATED GAS UNITS AND VENUE/BRIDGE COSTS"))
    return result


async def refresh_paper_costs(client):
    global _LAST_ATTEMPT
    now=time.time()
    with _LOCK:
        if now-_LAST_ATTEMPT<60:
            return
        _LAST_ATTEMPT=now
    try:
        # Gas models need the native gas token only. An unavailable stablecoin
        # must not discard otherwise fresh per-chain PAPER estimates.
        prices=await fetch_verified_references(spot_references, tuple(set(NATIVE_GAS.values())), client)
        async def gas(chain):
            try:
                url=_rpc_url(chain)
                identity,price=await asyncio.gather(
                    _receipt_rpc(client,url,"eth_chainId",[],981),
                    _receipt_rpc(client,url,"eth_gasPrice",[],982))
                if int(identity,16)!=chain or not 0<int(price,16)<10**18:
                    raise ValueError("Invalid network gas")
                rate=float(_price(prices,NATIVE_GAS[chain],int(time.time())))
                return chain,int(price,16),rate
            except Exception:
                return None
        rows=await asyncio.gather(*(gas(c) for c in NATIVE_GAS))
        valid=[r for r in rows if r is not None]
        estimates=build_estimates(gas_prices={c:g for c,g,_ in valid},
                                 native_usd={c:p for c,_,p in valid},now=time.time())
        with _LOCK:
            _CACHE.update(estimates)
    except Exception:
        LOG.warning("PAPER route estimate refresh unavailable; using labeled indicative fallback")
