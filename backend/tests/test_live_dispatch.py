"""Controlled concurrency tests: no sleeps for timing, no network or signing."""
import asyncio

import pytest

from backend.live_session_dispatch import LiveSessionDispatch
from backend.live_owner_coordination import coordinate_owner, owner_execution, _LOOPS
from backend import shared_evm_live_worker as worker
from backend.shared_evm_strategy_execution import derive_evm_strategy_signal_key


def row(owner, asset="LINK", **kw):
    return dict(privy_did=owner, asset=asset, **kw)


def test_slow_wallet_does_not_hold_next_page_and_pending_rows_are_coalesced():
    async def check():
        slow_started = asyncio.Event()
        release = asyncio.Event()
        fast_done = asyncio.Event()
        calls = []
        async def execute(r):
            calls.append((r["privy_did"], r.get("revision")))
            if r["privy_did"] == "slow":
                slow_started.set()
                await release.wait()
            if r["privy_did"] == "new-page":
                fast_done.set()
        d = LiveSessionDispatch(execute, lambda: True, slots=2)
        try:
            d.submit([row("slow"), row("fast")])
            await asyncio.wait_for(slow_started.wait(), 2)
            # This page is accepted without waiting for the slow first page.
            d.submit([row("new-page", revision=1)])
            d.submit([row("new-page", revision=2)])
            await asyncio.wait_for(fast_done.wait(), 2)
            assert ("new-page", 2) in calls
            assert ("new-page", 1) not in calls
            assert not release.is_set()
        finally:
            await d.stop()
        assert not d.tasks and not d.pending
    asyncio.run(check())


def test_bounded_concurrency_and_removed_sessions_never_form_extra_tasks():
    async def check():
        entered = asyncio.Event()
        release = asyncio.Event()
        calls = []
        async def execute(r):
            calls.append(r["privy_did"])
            entered.set()
            await release.wait()
        d = LiveSessionDispatch(execute, lambda: True, slots=1)
        try:
            d.submit([row("first"), row("deleted"), row("kept")])
            await entered.wait()
            d.discard_missing({("first", "LINK"), ("kept", "LINK")})
            assert len(d.tasks) == 1
            assert list(d.pending) == [("kept", "LINK")]
            d.submit([row("kept", revision=3)] * 100)
            assert len(d.pending) == 1
        finally:
            await d.stop()
        assert calls == ["first"]
    asyncio.run(check())


def test_failed_coin_does_not_retry_and_next_coin_progresses():
    async def check():
        completed = asyncio.Event()
        calls = []
        async def execute(r):
            calls.append(r["asset"])
            if r["asset"] == "LINK":
                raise ValueError("Ambiguous original send")
            completed.set()
        d = LiveSessionDispatch(execute, lambda: True)
        try:
            d.submit([row("owner"), row("owner", "UNI")])
            await asyncio.wait_for(completed.wait(), 2)
            assert calls == ["LINK", "UNI"]
        finally:
            await d.stop()
    asyncio.run(check())


def test_reconciliation_and_signals_share_owner_lock_without_child_inheritance():
    async def check():
        first_entered = asyncio.Event()
        other_entered = asyncio.Event()
        release = asyncio.Event()
        calls = []
        @coordinate_owner
        async def nested(*, did):
            calls.append("nested")
        @coordinate_owner
        async def operation(*, did, first=False):
            if first:
                first_entered.set()
                await nested(did=did)
                await release.wait()
            calls.append(did)
            if did == "independent":
                other_entered.set()
        first = asyncio.create_task(operation(did="owner", first=True))
        await first_entered.wait()
        same = asyncio.create_task(operation(did="owner"))
        other = asyncio.create_task(operation(did="independent"))
        await asyncio.wait_for(other_entered.wait(), 2)
        assert not same.done()
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
        await asyncio.wait_for(same, 2)
        await other
        assert calls == ["nested", "independent", "owner"]
        assert not _LOOPS[asyncio.get_running_loop()]
    asyncio.run(check())


def test_cancelled_waiter_does_not_remove_active_owner_lock():
    async def check():
        async with owner_execution("owner"):
            async def child():
                async with owner_execution("owner"):
                    pytest.fail("Child must not inherit parent's owner lock")
            task = asyncio.create_task(child())
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            assert "owner" in _LOOPS[asyncio.get_running_loop()]
        assert not _LOOPS[asyncio.get_running_loop()]
    asyncio.run(check())


def test_scanner_drains_multiple_pages_before_cadence_sleep(monkeypatch):
    rows = [row(f"did:privy:{i:03}") for i in range(205)]
    cursors, delays, submitted = [], [], []
    def query(limit, *, after, wrap):
        assert limit == 100 and wrap is False
        cursors.append(after)
        return [r for r in rows if after is None or (r["privy_did"],r["asset"]) > after][:limit]
    class Dispatch:
        def __init__(self,*args): pass
        def submit(self, page): submitted.extend(page)
        def discard_missing(self,seen): assert len(seen) == 205
        async def stop(self): pass
    async def sleep(seconds):
        delays.append(seconds)
        if seconds > 0:
            raise asyncio.CancelledError()
    monkeypatch.setattr(worker,"owner_started_evm_sessions",query)
    monkeypatch.setattr(worker,"_persist_evm_worker_heartbeat",lambda:None)
    monkeypatch.setattr(worker,"evm_auto_worker_enabled",lambda:True)
    monkeypatch.setattr(worker,"LiveSessionDispatch",Dispatch)
    monkeypatch.setattr(worker.asyncio,"sleep",sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(worker.SharedEvmLiveWorker(None)._run())
    assert submitted == rows
    assert cursors == [None, ("did:privy:099","LINK"),("did:privy:199","LINK")]
    assert delays[:2] == [0,0]
    assert 0 < delays[-1] <= 30


@pytest.mark.parametrize("asset", sorted(worker._ASSETS))
def test_same_minute_keeps_one_durable_signal_identity(asset):
    # Direction cannot bypass the original minute's durable claim.
    args = dict(did="did:privy:owner",asset=asset,stable="USDT" if asset=="BNB" else "USDC",
                strategy_run_id="owner_20261206T000000000000")
    first = derive_evm_strategy_signal_key(**args,side="BUY",signal_event_id="market_30000000")
    assert first == derive_evm_strategy_signal_key(**args,side="SELL",signal_event_id="market_30000000")
    assert first != derive_evm_strategy_signal_key(**args,side="BUY",signal_event_id="market_30000001")
