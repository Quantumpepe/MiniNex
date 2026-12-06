"""Event-controlled worker tests; no database, wallets or external requests."""
import asyncio
import pytest
from backend import shared_evm_live_worker as worker


def test_slow_accounting_cannot_block_signals_and_stop_cancels_all_tasks(monkeypatch):
    async def check():
        capture_started = asyncio.Event()
        signal_completed = asyncio.Event()
        blocked = asyncio.Event()
        actual_sleep = asyncio.sleep
        async def fast_sleep(_):
            await actual_sleep(0)
        async def capture(*, client, capture_only):
            assert capture_only is True
            capture_started.set()
            await blocked.wait()
        async def idle(*args, **kwargs):
            pass
        async def batch(*args, **kwargs):
            await capture_started.wait()
            signal_completed.set()
        async def unrelated(self):
            await blocked.wait()
        class NoNetworkClient:
            def __init__(self,*args,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
        # Test scheduling, not platform SSL certificate-store initialization.
        monkeypatch.setattr(worker.httpx,"AsyncClient",NoNetworkClient)
        monkeypatch.setattr(worker,"prepare_owner_evm_references",idle)
        monkeypatch.setattr(worker.asyncio, "sleep", fast_sleep)
        monkeypatch.setattr(worker, "evm_auto_worker_enabled", lambda: True)
        monkeypatch.setattr(worker, "_persist_evm_worker_heartbeat", lambda: None)
        monkeypatch.setattr(worker, "owner_started_evm_sessions", lambda *a,**kw:
                            [{"privy_did":"did:privy:test","asset":"LINK"}])
        for name in ("reconcile_original_router_approvals_once",
                     "reconcile_submitted_evm_swaps_once", "reconcile_native_buy_cycle_once",
                     "reconcile_native_sell_once", "reconcile_auto_fee_receipts_once",
                     "run_owner_approved_auto_fee_batch"):
            monkeypatch.setattr(worker, name, idle)
        monkeypatch.setattr(worker, "reconcile_verified_erc20_fees_once", capture)
        monkeypatch.setattr(worker, "execute_owner_evm_live_tick", batch)
        monkeypatch.setattr(worker.SharedEvmLiveWorker, "_run_bridge_receipts", unrelated)
        monkeypatch.setattr(worker.SharedEvmLiveWorker, "_run_net_accounting", unrelated)
        instance = worker.SharedEvmLiveWorker(object())
        await instance.start()
        tasks = (instance._task, instance._bridge_task, instance._net_accounting_task,
                 instance._reconciliation_task, instance._token_accounting_task)
        try:
            await instance.start()
            assert instance._token_accounting_task is tasks[-1]
            await asyncio.wait_for(signal_completed.wait(), 3)
            assert not blocked.is_set()
        finally:
            await instance.stop()
        assert all(t.done() for t in tasks)
        assert instance._token_accounting_task is None
        await instance.stop()
    asyncio.run(check())


def test_accounting_failure_recovers_without_overlapping_passes(monkeypatch):
    async def check():
        calls = []
        async def no_delay(_): pass
        async def capture(*, client, capture_only):
            calls.append(capture_only)
            if len(calls) == 1:
                raise ValueError("Unavailable historical reference")
            raise asyncio.CancelledError()
        monkeypatch.setattr(worker, "evm_auto_worker_enabled", lambda: True)
        monkeypatch.setattr(worker.asyncio, "sleep", no_delay)
        monkeypatch.setattr(worker, "reconcile_verified_erc20_fees_once", capture)
        with pytest.raises(asyncio.CancelledError):
            await worker.SharedEvmLiveWorker(object())._run_token_accounting()
        assert calls == [True, True]
    asyncio.run(check())
