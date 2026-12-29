"""Tool calls that arrive together take turns in their browser session."""

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastmcp import Client, FastMCP

from browsercontrol import turns
from browsercontrol.browser import BrowserManager
from browsercontrol.resources import SessionBindingMiddleware
from browsercontrol.session import Session
from browsercontrol.tools import (
    register_form_tools,
    register_interaction_tools,
    register_navigation_tools,
    register_network_tools,
    register_session_tools,
    register_waiting_tools,
)
from browsercontrol.tools._on_demand import CALL_TOOL, load_on_demand

MODULES = ("forms", "interaction", "navigation", "network", "sessions", "waiting")
FIELDS = 6
PAGE = (
    "".join(f'<input id="t{i}"><input id="c{i}" type="checkbox">' for i in range(FIELDS))
    + """<button id="go" onclick="fetch('https://api.test/save');
      setTimeout(() => document.body.append('All saved'), 300)">Go</button>"""
)


@pytest.fixture
async def manager(tmp_path: Path) -> AsyncIterator[BrowserManager]:
    mgr = BrowserManager()
    with patch("browsercontrol.browser.config.user_data_dir", tmp_path / "profile"):
        await mgr.start()
        await mgr.session.context.route(  # type: ignore[union-attr]
            "https://api.test/**",
            lambda route: route.fulfill(body="ok", headers={"access-control-allow-origin": "*"}),
        )
        try:
            await mgr.page.set_content(PAGE)
            await mgr.screenshot_with_som()
            yield mgr
        finally:
            await mgr.stop()


@pytest.fixture
async def server(manager: BrowserManager) -> AsyncIterator[FastMCP]:
    mcp = FastMCP("test")
    mcp.add_middleware(SessionBindingMiddleware())
    for register in (
        register_form_tools,
        register_interaction_tools,
        register_navigation_tools,
        register_network_tools,
        register_session_tools,
        register_waiting_tools,
    ):
        register(mcp)
    patches = [patch(f"browsercontrol.tools.{name}.browser", manager) for name in MODULES]
    patches.append(patch("browsercontrol.resources.browser", manager))
    for p in patches:
        p.start()
    yield mcp
    for p in patches:
        p.stop()


def eid(manager: BrowserManager, dom_id: str) -> int:
    return next(i for i, e in manager.get_element_map().items() if e["id"] == dom_id)


def text(result: Any) -> str:
    return next(block.text for block in result.content if block.type == "text")


@pytest.mark.browser
async def test_fields_filled_together_all_get_their_value(
    server: FastMCP, manager: BrowserManager
) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    for i in range(FIELDS):
        calls.append(("type_text", {"element_id": eid(manager, f"t{i}"), "text": f"v{i}"}))
        calls.append(("check_checkbox", {"element_id": eid(manager, f"c{i}")}))
    start = time.monotonic()
    async with Client(server) as client:
        await asyncio.gather(*(client.call_tool(name, args) for name, args in calls))
    state = await manager.page.evaluate(
        "[...document.querySelectorAll('input')].map(e => e.type === 'checkbox' ? e.checked : e.value)"
    )
    assert state == [x for i in range(FIELDS) for x in (f"v{i}", True)]
    assert time.monotonic() - start < 9


@pytest.mark.browser
@pytest.mark.parametrize("on_demand", [False, True])
@pytest.mark.parametrize("wait_first", [False, True])
async def test_waiting_for_a_response_beside_its_click(
    server: FastMCP, manager: BrowserManager, on_demand: bool, wait_first: bool
) -> None:
    wait: tuple[str, dict[str, Any]] = (
        "wait_for_response",
        {"url_pattern": "/save", "timeout_seconds": 5},
    )
    if on_demand:
        load_on_demand(server, {"wait_for_response", "click"})
        wait = (CALL_TOOL, {"name": wait[0], "arguments": wait[1]})
    calls = [("click", {"element_id": eid(manager, "go")}), wait]
    async with Client(server) as client:
        results = await asyncio.wait_for(
            asyncio.gather(
                *(client.call_tool(n, a) for n, a in (calls[::-1] if wait_first else calls))
            ),
            15,
        )
    assert "Timed out" not in text(results[0 if wait_first else 1])


@pytest.mark.browser
async def test_click_then_wait_for_text_sent_together(
    server: FastMCP, manager: BrowserManager
) -> None:
    async with Client(server) as client:
        _, waited, typed = await asyncio.gather(
            client.call_tool("click", {"element_id": eid(manager, "go")}),
            client.call_tool("wait_for", {"text": "All saved"}),
            client.call_tool("type_text", {"element_id": eid(manager, "t0"), "text": "after"}),
        )
    assert "imed out" not in text(waited)
    assert "Typed 'after'" in text(typed)


async def test_calls_run_in_order_and_other_sessions_do_not_wait() -> None:
    one, two = Session("one"), Session("two")
    log: list[str] = []

    async def work(session: Session, name: str, seconds: float) -> None:
        async with turns.take_turn(lambda: session):
            log.append(f"{name} starts")
            await asyncio.sleep(seconds)
            log.append(f"{name} ends")

    await asyncio.gather(work(one, "a", 0.1), work(one, "b", 0), work(two, "c", 0))
    assert log == ["a starts", "c starts", "c ends", "a ends", "b starts", "b ends"]


async def test_a_call_follows_a_session_switch_made_before_it() -> None:
    one, two = Session("one"), Session("two")
    current = one

    async def switch() -> None:
        nonlocal current
        async with turns.take_turn(lambda: current):
            await asyncio.sleep(0.01)
            current = two

    async def after() -> tuple[bool, bool]:
        async with turns.take_turn(lambda: current):
            return one.turn.locked(), two.turn.locked()

    _, locked = await asyncio.gather(switch(), after())
    assert locked == (False, True)
    assert not one.turn.locked() and not two.turn.locked()


async def test_errors_and_cancellation_free_the_session() -> None:
    session = Session("one")
    with pytest.raises(ValueError, match="boom"):
        async with turns.take_turn(lambda: session), turns.let_others_run():
            raise ValueError("boom")
    assert not session.turn.locked()

    async def hang() -> None:
        async with turns.take_turn(lambda: session), turns.let_others_run():
            await asyncio.sleep(60)

    task = asyncio.create_task(hang())
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not session.turn.locked()


@pytest.mark.parametrize("ticks", range(1, 7))
async def test_a_call_cancelled_as_its_turn_comes_does_not_run(ticks: int) -> None:
    """Python 3.11's asyncio.wait_for drops a cancellation that arrives as the wait ends."""
    session = Session("one")

    async def call() -> None:
        async with turns.take_turn(lambda: session):
            await asyncio.sleep(0.05)

    task = asyncio.create_task(call())
    for _ in range(ticks):
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not session.turn.locked()


async def test_a_stuck_call_does_not_block_the_session_for_good(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(turns, "MAX_WAIT_S", 0.05)
    session = Session("one")
    async with session.turn:
        async with turns.take_turn(lambda: session) as first:
            assert first
        assert session.turn.locked()  # still held by the stuck call


async def test_a_nested_call_does_not_wait_for_itself() -> None:
    session = Session("one")
    async with turns.take_turn(lambda: session) as outer:
        async with turns.take_turn(lambda: session) as inner:
            assert (outer, inner) == (True, False)
        assert session.turn.locked()
