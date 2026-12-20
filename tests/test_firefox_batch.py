"""act and wait_for in Firefox: the tab a batch is bound to, what its report keeps, and settling."""

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastmcp import FastMCP

from browsercontrol.firefox.attachment import ActResult, ElementRef, FillResult
from browsercontrol.firefox.messages import BATCH_TAB_CHANGED, KEY_NOT_EMULATED, RESTRICTED_PAGE
from browsercontrol.firefox.tab import FirefoxRestrictedError
from browsercontrol.tools.batch import register_batch_tools
from browsercontrol.tools.waiting import register_waiting_tools


@pytest.fixture
def fx(firefox_browser_manager: MagicMock) -> Any:
    firefox = firefox_browser_manager.firefox
    firefox.click.return_value = ActResult(mutations=2, url_changed=False)
    firefox.fill.return_value = FillResult("fill")
    firefox.press.return_value = True
    firefox_browser_manager.get_element_map.return_value = {3: {"tag": "input", "type": "text"}}
    return firefox


async def _tool(manager: MagicMock, module: str, name: str) -> Any:
    mcp = FastMCP("test")
    {"batch": register_batch_tools, "waiting": register_waiting_tools}[module](mcp)
    found = await mcp.get_tool(name)
    assert found is not None
    return found.fn


@pytest.fixture
def act(firefox_browser_manager: MagicMock) -> Any:
    with patch("browsercontrol.tools.batch.browser", firefox_browser_manager):
        yield lambda: _tool(firefox_browser_manager, "batch", "act")


@pytest.mark.asyncio
async def test_act_stops_when_its_tab_is_no_longer_the_agents(
    act: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    # The user stops sharing tab 7 during step 2; another shared tab (9) becomes active.
    tab_ids = iter([7, 7, 7, 9])
    fx.active_tab.side_effect = lambda: MagicMock(tab_id=next(tab_ids))
    run = await act()
    text, _ = await run(
        [
            {"action": "click", "element_id": 3},
            {"action": "wait", "seconds": 0},
            {"action": "type", "element_id": 3, "text": "secret"},
        ],
        stop_on_error=False,
    )
    assert text.split("\n\n")[0].splitlines()[1:] == [
        "  1. ok: clicked [3]",
        "  2. ok: waited 0ms",
        f"  3. FAILED (type): {BATCH_TAB_CHANGED}",
    ]
    fx.fill.assert_not_awaited()
    # Tab events are applied once before the batch (firefox_call), then before every step.
    assert firefox_browser_manager.sync_firefox.call_count == 4


@pytest.mark.asyncio
async def test_act_refuses_an_element_resolved_in_another_tab(
    act: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    # Resolving applied a tab event: the element now belongs to tab 9.
    firefox_browser_manager.resolve_ref.return_value = ElementRef(
        3, 9, 0, "g1f0-3", None, (0, 0, 10, 10)
    )
    run = await act()
    text, _ = await run(
        [{"action": "type", "element_id": 3, "text": "x"}, {"action": "press", "key": "a"}],
        stop_on_error=False,
    )
    assert f"  1. FAILED (type): {BATCH_TAB_CHANGED}\n  ... 1 remaining step(s) skipped" in text
    fx.fill.assert_not_awaited()
    fx.press.assert_not_awaited()


@pytest.mark.asyncio
async def test_act_hides_text_typed_into_a_nested_password_field(act: Any, fx: Any) -> None:
    # The element map shows a text-box widget; the field it focused is a password field.
    fx.fill.return_value = FillResult("custom", password=True)
    run = await act()
    text, _ = await run([{"action": "type", "element_id": 3, "text": "hunter2"}])
    assert "typed ******* into [3]" in text and "hunter2" not in text


@pytest.mark.asyncio
async def test_act_keeps_its_report_when_the_screenshot_fails(
    act: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.screenshot_with_som.side_effect = RuntimeError("disconnected")
    fx.press.return_value = False
    run = await act()
    text = await run([{"action": "press", "key": "Control+T"}])
    assert text == (
        "Ran 1 of 1 step(s), 0 failed:\n  1. ok: pressed Control+T"
        "\n\nThe screenshot after the steps failed: disconnected"
        f"\n\n{KEY_NOT_EMULATED.format(key='Control+T')}"
    )


@pytest.mark.asyncio
async def test_act_keeps_its_caveats_on_a_page_firefox_keeps_out(
    act: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.screenshot_with_som.side_effect = FirefoxRestrictedError("about:x")
    fx.press.return_value = False
    run = await act()
    text = await run([{"action": "press", "key": "Control+T"}])
    assert text == (
        "Ran 1 of 1 step(s), 0 failed:\n  1. ok: pressed Control+T"
        f"\n\n{RESTRICTED_PAGE.format(url='about:x')}"
        f"\n\n{KEY_NOT_EMULATED.format(key='Control+T')}"
    )


@pytest.mark.asyncio
async def test_wait_for_reports_a_page_that_never_settles(
    fx: Any, firefox_browser_manager: MagicMock
) -> None:
    fx.settle.return_value = False
    with patch("browsercontrol.tools.waiting.browser", firefox_browser_manager):
        wait_for = await _tool(firefox_browser_manager, "waiting", "wait_for")
        text, _ = await wait_for(timeout_seconds=0.2)
    fx.settle.assert_awaited_once_with(200)
    assert text.startswith("Timed out after 0.2s waiting for the page to settle\n\n")
