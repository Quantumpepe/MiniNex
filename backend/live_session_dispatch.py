"""Bound active wallet work without imposing session/trade limits.

At most one pending row per owner/asset; fresh scans replace queued settings.
Slow wallets retain their own task while free slots immediately serve others.
No order retry, signal dedup state or financial state is stored here.
"""
import asyncio
from collections import OrderedDict
from contextlib import aclosing
import logging

LOG = logging.getLogger("mininex.live_dispatch")


class LiveSessionDispatch:
    def __init__(self, execute, enabled, prepare=None, *, slots=8):
        if type(slots) is not int or slots < 1:
            raise ValueError("Positive worker concurrency required")
        self.execute = execute
        self.enabled = enabled
        self.prepare = prepare
        self.preparation_slots = asyncio.Semaphore(slots)
        self.slots = slots
        self.pending = OrderedDict()
        self.tasks = {}
        self.preparations = {}
        self.closed = False

    def submit(self, rows):
        if self.closed:
            raise RuntimeError("Worker dispatcher stopped")
        for row in rows:
            if (type(row) is not dict or type(row.get("privy_did")) is not str
                    or type(row.get("asset")) is not str):
                continue
            self.pending[(row["privy_did"], row["asset"])] = dict(row)
        self._pump()

    def discard_missing(self, seen):
        for key in list(self.pending):
            if key not in seen:
                self.pending.pop(key, None)

    def _pump(self):
        if self.closed or not self.enabled():
            return
        for did, _ in self.pending:
            if len(self.tasks) >= self.slots:
                break
            if did not in self.tasks:
                task = asyncio.create_task(self._wallet(did), name="mininex-live-owner")
                self.tasks[did] = task
                task.add_done_callback(lambda done, owner=did: self._finished(owner, done))

    def _finished(self, did, task):
        self.tasks.pop(did, None)
        if not task.cancelled():
            error = task.exception()
            if error is not None:
                LOG.error("LIVE wallet task failed", exc_info=error)
        self._pump()

    async def _wallet(self, did):
        # Process the current wallet page once, then release the slot fairly.
        # A new scan can replace pending rows while another session awaits RPC.
        keys = [key for key in self.pending if key[0] == did]
        async with aclosing(self._ready_keys(keys)) as ready:
            async for key in ready:
                if not self.enabled():
                    return
                row = self.pending.pop(key, None)
                if row is None:
                    continue
                try:
                    await self.execute(row)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    LOG.exception("LIVE session deferred; original journal remains authoritative")

    async def _prepare_key(self, key):
        async with self.preparation_slots:
            row = self.pending.get(key)
            if row is not None and self.enabled():
                try:
                    await self.prepare(dict(row))
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # Public reference warming is optional, never authority to send.
                    LOG.warning("LIVE reference preparation unavailable; execution rechecks")
        return key

    async def _ready_keys(self, keys):
        if self.prepare is None:
            for key in keys:
                yield key
            return
        # Start the first coin immediately. Warming its references first would
        # serialize price latency before its existing parallel wallet reads.
        pending = list(keys[1:])
        tasks = {}
        for key in pending:
            task=self.preparations.get(key)
            if task is None:
                task=asyncio.create_task(self._prepare_key(key),name="mininex-live-reference")
                self.preparations[key]=task
                task.add_done_callback(lambda done,k=key:self.preparations.pop(k,None))
            tasks[key]=task
        if keys:
            yield keys[0]
        while pending:
            # Prefer ready references, but NEVER wait for optional warming.
            key=next((key for key in pending if tasks[key].done()),pending[0])
            pending.remove(key)
            yield key
        # Let shared provider refreshes finish under their own HTTP timeouts.
        # Cancelling them when an owner finishes could invalidate the shared
        # cache and impose its retry cooldown on unrelated LIVE consumers.
        # They are coalesced by key, concurrency-bounded and awaited on stop.

    async def stop(self):
        self.closed = True
        self.pending.clear()
        tasks = list(self.tasks.values())+list(self.preparations.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.tasks.clear()
        self.preparations.clear()
