"""Process-local coordination for workers sharing an owner's EVM capital.

All current central routes touch Ethereum settlement, including remote chains.
The lock therefore covers the owner, not the coin's displayed chain. Durable
SQL reservations and one-shot send journals remain the cross-process authority.
"""
import asyncio
from contextlib import asynccontextmanager
from functools import wraps
import inspect
from weakref import WeakKeyDictionary

_LOOPS = WeakKeyDictionary()


@asynccontextmanager
async def owner_execution(did):
    if type(did) is not str or not did:
        raise ValueError("Original owner identity required")
    states = _LOOPS.setdefault(asyncio.get_running_loop(), {})
    state = states.setdefault(did, {"lock": asyncio.Lock(), "holder": None, "users": 0})
    task = asyncio.current_task()
    # Nested original-order operations in the SAME task must not deadlock.
    # A spawned child task does not inherit ownership.
    if state["holder"] is task:
        yield
        return
    state["users"] += 1
    try:
        async with state["lock"]:
            state["holder"] = task
            try:
                yield
            finally:
                state["holder"] = None
    finally:
        state["users"] -= 1
        if not state["users"]:
            states.pop(did, None)


def coordinate_owner(function):
    """Guard a complete read/claim/send operation, before short-lived quotes."""
    signature = inspect.signature(function)
    @wraps(function)
    async def guarded(*args, **kwargs):
        arguments = signature.bind(*args, **kwargs).arguments
        did = arguments.get("did")
        if did is None:
            row = arguments.get("row", arguments.get("obligation"))
            did = row.get("privy_did") if type(row) is dict else None
        async with owner_execution(did):
            return await function(*args, **kwargs)
    return guarded
