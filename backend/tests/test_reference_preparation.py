import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from backend.live_session_dispatch import LiveSessionDispatch
from backend import shared_evm_live_worker as worker
from backend.live_owner_coordination import owner_execution


def row(asset="LINK", owner="did:privy:test", revision=1):
    return dict(privy_did=owner,asset=asset,stable="USDC",chain_id=1,
                budget_revision=revision,budget_usd=100,pending_buy_usd=Decimal(0),
                started_by_owner_at=datetime.now(timezone.utc),mode="AUTO",horizon="15m")


def test_first_coin_never_waits_for_warming_and_ready_coin_is_preferred():
    async def check():
        slow=asyncio.Event();fast=asyncio.Event();calls=[];running=0
        async def prepare(r):
            if r["asset"]=="LINK":await slow.wait()
            else:fast.set()
        async def execute(r):
            nonlocal running
            running+=1
            assert running==1
            calls.append(r["asset"])
            if r["asset"]=="ETH":await fast.wait()
            await asyncio.sleep(0)
            running-=1
        dispatch=LiveSessionDispatch(execute,lambda:True,prepare,slots=2)
        try:
            dispatch.submit([row("ETH"),row(),row("UNI")])
            async with asyncio.timeout(1):
                while len(calls)<3:await asyncio.sleep(0)
            assert calls==["ETH","UNI","LINK"]
            assert not slow.is_set()
        finally:await dispatch.stop()
    asyncio.run(check())


def test_preparation_never_pins_an_old_budget_and_removed_row_is_not_executed():
    async def check():
        entered=asyncio.Event();release=asyncio.Event();done=asyncio.Event();seen=[]
        async def prepare(r):entered.set();await release.wait()
        async def execute(r):
            if r["asset"]=="ETH":await release.wait();return
            seen.append(r);done.set()
        d=LiveSessionDispatch(execute,lambda:True,prepare)
        try:
            d.submit([row("ETH"),row(),row("UNI")]);await entered.wait()
            d.submit([row(revision=9)])
            d.discard_missing({("did:privy:test","LINK")})
            release.set();await asyncio.wait_for(done.wait(),1)
        finally:await d.stop()
        assert len(seen)==1 and seen[0]["budget_revision"]==9
    asyncio.run(check())


def test_preparation_has_global_bound_and_shutdown_awaits_all_children():
    async def check():
        entered=asyncio.Event();blocked=asyncio.Event();running=0;peak=0
        async def prepare(r):
            nonlocal running,peak
            running+=1;peak=max(peak,running)
            if running==2:entered.set()
            try:await blocked.wait()
            finally:running-=1
        async def execute(r):await blocked.wait()
        d=LiveSessionDispatch(execute,lambda:True,prepare,slots=2)
        d.submit([row(a,owner=o) for o in ("a","b","c") for a in ("LINK","UNI","QNT")])
        await asyncio.wait_for(entered.wait(),1)
        await d.stop()
        assert peak==2 and running==0
        assert not d.pending and not d.tasks
        assert not [t for t in asyncio.all_tasks() if t.get_name()=="mininex-live-reference"]
    asyncio.run(check())


def test_failed_preparation_does_not_skip_original_execution_validation():
    async def check():
        done=asyncio.Event();failed=asyncio.Event();calls=[]
        async def prepare(r):
            failed.set()
            raise ValueError("provider unavailable")
        async def execute(r):
            calls.append(r["asset"])
            if r["asset"]=="ETH":await failed.wait()
            else:done.set()
        d=LiveSessionDispatch(execute,lambda:True,prepare)
        try:
            d.submit([row("ETH"),row()]);await asyncio.wait_for(done.wait(),1)
        finally:await d.stop()
        assert calls==["ETH","LINK"]
    asyncio.run(check())


def test_owner_completion_does_not_cancel_shared_refresh_or_duplicate_it_next_scan():
    async def check():
        entered=asyncio.Event();release=asyncio.Event();calls=0;cancelled=False
        async def prepare(r):
            nonlocal calls,cancelled
            calls+=1;entered.set()
            try:await release.wait()
            except asyncio.CancelledError:cancelled=True;raise
        async def execute(r):await entered.wait()
        d=LiveSessionDispatch(execute,lambda:True,prepare)
        try:
            for _ in range(2):
                d.submit([row("ETH"),row()])
                async with asyncio.timeout(1):
                    while d.tasks:await asyncio.sleep(0)
                assert not cancelled and calls==1
            assert len(d.preparations)==1
        finally:await d.stop()
        assert cancelled and not d.preparations
    asyncio.run(check())


@pytest.mark.parametrize("action",["BUY","SELL","WAIT"])
def test_public_reference_warming_can_run_during_owner_lock_without_wallet_access(monkeypatch,action):
    calls=[]
    monkeypatch.setattr(worker,"verified_live_evm_momentum",lambda *a,**k:{"action":action})
    async def rates(asset,stable):calls.append((asset,stable));return {}
    async def forbidden(*a,**k):pytest.fail("Preparation must not touch owner funds or execution")
    monkeypatch.setattr(worker,"fetch_evm_policy_reference_rates",rates)
    monkeypatch.setattr(worker,"check_evm_source_allowance",forbidden)
    monkeypatch.setattr(worker,"execute_internal_evm_strategy_signal",forbidden)
    async def check():
        async with owner_execution("did:privy:test"):
            await asyncio.wait_for(asyncio.create_task(worker.prepare_owner_evm_references(row(),market=None)),1)
    asyncio.run(check())
    assert calls==([] if action=="WAIT" else [("LINK","USDC")])


@pytest.mark.parametrize("asset",sorted(worker._ASSETS))
def test_owner_exit_never_waits_for_optional_reference_warming(monkeypatch,asset):
    r=row(asset);r["session_status"]="EXIT_PENDING"
    monkeypatch.setattr(worker,"_trusted_live_session",lambda value:value)
    async def forbidden(*a,**kw):pytest.fail("Exit must not fetch optional references")
    monkeypatch.setattr(worker,"fetch_evm_policy_reference_rates",forbidden)
    asyncio.run(worker.prepare_owner_evm_references(r,market=None))
