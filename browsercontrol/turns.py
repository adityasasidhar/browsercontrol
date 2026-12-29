"""Tool calls in one browser session take turns.

Models send several calls at once. Each call renumbers the page when it takes its screenshot,
so a call that is still looking for its element would lose it. Calls therefore run one after
another in the order they arrive; other sessions are not held up.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable
from contextvars import ContextVar
from dataclasses import dataclass

from browsercontrol.session import Session

logger = logging.getLogger(__name__)

# Go ahead after this long, so a call that never ends cannot block its session for good.
MAX_WAIT_S = 60.0


@dataclass
class _Turn:
    lock: asyncio.Lock
    held: bool


_current: ContextVar[_Turn | None] = ContextVar("bc_turn", default=None)


async def _acquire(lock: asyncio.Lock) -> bool:
    try:
        # Not wait_for: on Python 3.11 it can drop a cancellation that arrives as the wait ends.
        async with asyncio.timeout(MAX_WAIT_S):
            await lock.acquire()
    except TimeoutError:
        logger.warning(f"Another tool call is still running after {MAX_WAIT_S:.0f}s; going ahead")
        return False
    return True


@contextlib.asynccontextmanager
async def take_turn(session: Callable[[], Session]) -> AsyncIterator[bool]:
    """Wait for the caller's session to be free. Yields False inside a call that has its turn.

    ``session`` is asked again after the wait: an earlier call may have switched sessions.
    """
    if _current.get() is not None:  # call_tool running another tool
        yield False
        return
    while True:
        lock = session().turn
        held = await _acquire(lock)
        if not held or session().turn is lock:
            break
        lock.release()
    turn = _Turn(lock, held)
    token = _current.set(turn)
    try:
        yield True
    finally:
        _current.reset(token)
        if turn.held:
            lock.release()


@contextlib.asynccontextmanager
async def let_others_run() -> AsyncIterator[None]:
    """Give up the turn during a wait that another call may have to end, then take it back."""
    turn = _current.get()
    if turn is None or not turn.held:
        yield
        return
    turn.held = False
    turn.lock.release()
    try:
        yield
    except asyncio.CancelledError:  # Nothing more will run, so do not queue again.
        raise
    except BaseException:
        turn.held = await _acquire(turn.lock)
        raise
    turn.held = await _acquire(turn.lock)
