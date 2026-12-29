"""The Firefox branches of the tools, against a stubbed attachment (``firefox_browser_manager``)."""

import logging
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import FastMCP

from browsercontrol.config import config
from browsercontrol.elements import StaleElementError
from browsercontrol.firefox.attachment import ActResult, FillResult
from browsercontrol.firefox.messages import (
    ARIA_UNAVAILABLE,
    FULL_PAGE_UNAVAILABLE,
    KEY_NOT_EMULATED,
    NO_REACTION,
    RESTRICTED_PAGE,
    STEP_UNAVAILABLE,
    WAITING_FOR_TAB,
)
from browsercontrol.firefox.tab import (
    ElementDisabledError,
    FirefoxRestrictedError,
    NoSharedTabError,
)
from browsercontrol.tools.batch import FIREFOX_STEP_ACTIONS, register_batch_tools
from browsercontrol.tools.content import register_content_tools
from browsercontrol.tools.forms import register_form_tools
from browsercontrol.tools.interaction import register_interaction_tools
from browsercontrol.tools.navigation import register_navigation_tools
from browsercontrol.tools.search import _format_matches, register_search_tools
from browsercontrol.tools.tabs import register_tab_tools
from browsercontrol.tools.waiting import register_waiting_tools

MODULES: dict[str, tuple[str, Callable[[FastMCP], None]]] = {
    "navigate": ("navigation", register_navigation_tools),
    "scroll": ("navigation", register_navigation_tools),
    "find": ("search", register_search_tools),
    "get_page_content": ("content", register_content_tools),
    "screenshot": ("content", register_content_tools),
    "tabs": ("tabs", register_tab_tools),
    "click": ("interaction", register_interaction_tools),
    "type_text": ("interaction", register_interaction_tools),
    "press_key": ("interaction", register_interaction_tools),
    "select_option": ("forms", register_form_tools),
    "check_checkbox": ("forms", register_form_tools),
    "wait_for": ("waiting", register_waiting_tools),
    "act": ("batch", register_batch_tools),
}


@pytest.fixture
def tool(firefox_browser_manager: MagicMock) -> Any:
    """``tool(name)`` returns that tool's function, with the Firefox manager patched in."""
    patches: list[Any] = []

    async def get(name: str) -> Any:
        module, register = MODULES[name]
        mcp = FastMCP("test")
        register(mcp)
        p = patch(f"browsercontrol.tools.{module}.browser", firefox_browser_manager)
        p.start()
        patches.append(p)
        found = await mcp.get_tool(name)
        assert found is not None
        return found.fn

    yield get
    for p in patches:
        p.stop()


@pytest.fixture
def fx(firefox_browser_manager: MagicMock) -> Any:
    firefox = firefox_browser_manager.firefox
    reacted = ActResult(mutations=2, url_changed=False)
    firefox.click.return_value = reacted
    firefox.click_at.return_value = reacted
    firefox.fill.return_value = FillResult("fill")
    firefox.press.return_value = True
    firefox.select.return_value = ("Blue", "b")
    firefox.check.return_value = True
    firefox.wait_for.return_value = []
    firefox_browser_manager.get_element_map.return_value = {
        3: {"tag": "button", "text": "Save", "_ref": "g1f0-3"}
    }
    return firefox


@pytest.mark.asyncio
async def test_navigate_in_firefox_checks_policy_then_goes(tool: Any, fx: Any) -> None:
    navigate = await tool("navigate")
    with patch.object(config, "allowed_domains", ["example.com"]):
        with pytest.raises(RuntimeError, match="not in BROWSER_ALLOWED_DOMAINS"):
            await navigate("https://evil.test/")
        fx.goto.assert_not_awaited()
        fx.goto.return_value = "https://example.com/"
        text, _ = await navigate("https://example.com/")
    fx.goto.assert_awaited_once_with("https://example.com/")
    assert text.startswith("Navigated to https://example.com/\n\n")


@pytest.mark.asyncio
async def test_navigate_back_in_firefox(tool: Any, fx: Any) -> None:
    navigate = await tool("navigate")
    text, _ = await navigate("back")
    fx.history.assert_awaited_once_with("back")
    assert text.startswith("Navigated back\n\n")


@pytest.mark.asyncio
async def test_navigate_failure_in_firefox_reports_with_screenshot(tool: Any, fx: Any) -> None:
    navigate = await tool("navigate")
    fx.goto.side_effect = RuntimeError("net::boom")
    text, _ = await navigate("https://example.com/")
    assert text.startswith("Error navigating to https://example.com/: net::boom")


@pytest.mark.asyncio
async def test_scroll_down_in_firefox(tool: Any, fx: Any) -> None:
    scroll = await tool("scroll")
    text, _ = await scroll("down", "medium")
    assert fx.scroll.await_args.args == (0, 400)
    assert text.startswith("Scrolled down by 400px")


@pytest.mark.asyncio
async def test_scroll_to_bottom_in_firefox(tool: Any, fx: Any) -> None:
    scroll = await tool("scroll")
    text, _ = await scroll("down", "bottom")
    fx.scroll_edge.assert_awaited_once_with("bottom")
    assert text.startswith("Scrolled to bottom")


@pytest.mark.asyncio
async def test_scroll_to_element_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    scroll = await tool("scroll")
    text, _ = await scroll(element_id=3)
    fx.scroll_into_view.assert_awaited_once_with(firefox_browser_manager.resolve_ref.return_value)
    assert text.startswith("Scrolled to element 3")


@pytest.mark.asyncio
async def test_scroll_to_element_stale_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.resolve_ref.side_effect = StaleElementError(3, "it moved")
    scroll = await tool("scroll")
    text, _ = await scroll(element_id=3)
    assert text.startswith("Error: Element 3 is stale")
    fx.scroll_into_view.assert_not_awaited()


MATCHES = [
    {
        "tag": "f0-0",
        "frameId": 0,
        "name": "button",
        "role": "button",
        "text": "Save",
        "exact": True,
    },
    {"tag": "f5-0", "frameId": 5, "name": "a", "role": "link", "text": "Save as", "exact": False},
]


@pytest.mark.asyncio
async def test_find_in_firefox_lists_like_chromium(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    fx.find_all.return_value = [dict(m) for m in MATCHES]
    infos = {"f0-0": {"ref": "g1f0-3", "inView": True}, "f5-0": {"ref": None, "inView": False}}
    fx.find_reveal.side_effect = lambda frame_id, tag, scroll=True: infos[tag]
    firefox_browser_manager.get_element_map.return_value = {3: {"_ref": "g1f0-3"}}
    find = await tool("find")
    text, _ = await find("save")
    expected = _format_matches(
        [(1, MATCHES[0], infos["f0-0"]), (2, MATCHES[1], infos["f5-0"])],
        total=2,
        nth=1,
        what="'save'",
        query="save",
        role=None,
        ref_to_id={"g1f0-3": 3},
    )
    assert text.split("\n\n")[0] == "\n".join(expected)
    assert expected[1] == "  1. button 'Save' -> element [3]  <- scrolled here"
    assert fx.find_reveal.await_args_list[0].args == (0, "f0-0")
    fx.find_all.assert_awaited_once_with("save", "", 50)


@pytest.mark.asyncio
async def test_find_in_firefox_without_matches(tool: Any, fx: Any) -> None:
    fx.find_all.return_value = []
    find = await tool("find")
    text, _ = await find("nothing", role="button")
    assert text.startswith("No matches for button 'nothing'.")


@pytest.mark.asyncio
async def test_get_page_content_markdown_in_firefox(tool: Any, fx: Any) -> None:
    fx.page_html.return_value = (
        '<h1 data-bc-id="g1f0-1">Hello</h1><p>World</p>',
        "Title",
        "https://a/",
    )
    read = await tool("get_page_content")
    text, _ = await read()
    assert text.startswith("# Hello\n\nWorld")
    assert "data-bc-id" not in text


@pytest.mark.asyncio
async def test_get_page_content_text_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    fx.read_text.return_value = "full text"
    read = await tool("get_page_content")
    assert await read(format="text", element_id=3) == "Element 3 text: full text"
    fx.read_text.assert_awaited_once_with(firefox_browser_manager.resolve_ref.return_value)


@pytest.mark.asyncio
async def test_get_page_content_text_stale_in_firefox(
    tool: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.resolve_ref.side_effect = StaleElementError(3, "it moved")
    read = await tool("get_page_content")
    assert (await read(format="text", element_id=3)).startswith("Error: Element 3 is stale")


@pytest.mark.asyncio
async def test_get_page_content_info_in_firefox(tool: Any, fx: Any) -> None:
    fx.page_html.return_value = ("<p>x</p>", "Mail", "https://mail.example/")
    read = await tool("get_page_content")
    assert await read(format="info") == "Title: Mail\nURL: https://mail.example/"


@pytest.mark.asyncio
async def test_get_page_content_aria_refused_in_firefox(tool: Any) -> None:
    read = await tool("get_page_content")
    assert await read(format="aria") == ARIA_UNAVAILABLE


@pytest.mark.asyncio
async def test_screenshot_full_page_refused_in_firefox(tool: Any) -> None:
    shot = await tool("screenshot")
    assert await shot(full_page=True) == FULL_PAGE_UNAVAILABLE


@pytest.mark.asyncio
async def test_clean_screenshot_in_firefox(tool: Any, firefox_browser_manager: MagicMock) -> None:
    firefox_browser_manager.tab = MagicMock(capture=AsyncMock(return_value=b"png"))
    shot = await tool("screenshot")
    text, image = await shot(annotate=False)
    assert text == "Screenshot captured (clean)"
    assert image.data == b"png"
    firefox_browser_manager.encode_screenshot.assert_called_once_with(b"png")


@pytest.mark.asyncio
async def test_annotated_screenshot_in_firefox(tool: Any) -> None:
    shot = await tool("screenshot")
    text, _ = await shot()
    assert text.startswith("Screenshot captured (annotated)")


@pytest.mark.asyncio
async def test_tabs_list_in_firefox(tool: Any, fx: Any) -> None:
    fx.list_tabs.return_value = [
        {"index": 0, "tabId": 7, "title": "Mail", "url": "https://m/", "active": True},
        {"index": 1, "tabId": 9, "title": "Docs", "url": "https://d/", "active": False},
    ]
    tabs = await tool("tabs")
    assert await tabs() == "Open Tabs:\n* [0] Mail - https://m/\n  [1] Docs - https://d/"


@pytest.mark.asyncio
async def test_tabs_new_checks_policy_in_firefox(tool: Any, fx: Any) -> None:
    tabs = await tool("tabs")
    with patch.object(config, "allowed_domains", ["example.com"]):
        with pytest.raises(RuntimeError):
            await tabs("new", url="https://evil.test/")
        fx.new_tab.assert_not_awaited()
        text, _ = await tabs("new", url="https://example.com/")
    fx.new_tab.assert_awaited_once_with("https://example.com/")
    assert text.startswith("Created new tab and navigated to https://example.com/")


@pytest.mark.asyncio
async def test_tabs_switch_and_close_in_firefox(tool: Any, fx: Any) -> None:
    tabs = await tool("tabs")
    assert (await tabs("switch", index=1))[0].startswith("Switched to tab 1")
    fx.switch_tab.assert_awaited_once_with(1)
    assert (await tabs("close", index=0))[0].startswith("Closed tab 0")
    fx.close_tab.assert_awaited_once_with(0)


@pytest.mark.asyncio
async def test_restricted_page_message_is_returned(tool: Any, fx: Any) -> None:
    fx.goto.side_effect = FirefoxRestrictedError("about:config")
    navigate = await tool("navigate")
    assert await navigate("https://example.com/") == RESTRICTED_PAGE.format(url="about:config")


@pytest.mark.asyncio
async def test_no_shared_tab_message_is_returned(tool: Any, fx: Any) -> None:
    fx.scroll.side_effect = NoSharedTabError()
    scroll = await tool("scroll")
    assert await scroll("down") == WAITING_FOR_TAB


@pytest.mark.asyncio
async def test_no_shared_tab_during_screenshot_is_returned(
    tool: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.screenshot_with_som.side_effect = NoSharedTabError()
    shot = await tool("screenshot")
    assert await shot() == WAITING_FOR_TAB


@pytest.mark.asyncio
async def test_click_in_firefox(tool: Any, fx: Any, firefox_browser_manager: MagicMock) -> None:
    click = await tool("click")
    text, _ = await click(3)
    assert fx.click.await_args.args[1:] == ("left", 1)
    assert fx.click.await_args.args[0] is firefox_browser_manager.resolve_ref.return_value
    assert text.startswith("Clicked element 3 (button: Save)\n\n")
    assert NO_REACTION not in text
    firefox_browser_manager.settle.assert_awaited()


@pytest.mark.asyncio
async def test_right_and_double_click_in_firefox(tool: Any, fx: Any) -> None:
    click = await tool("click")
    assert (await click(3, button="right"))[0].startswith("Right-clicked element 3")
    assert fx.click.await_args.args[1:] == ("right", 1)
    assert (await click(3, count=2))[0].startswith("Double-clicked element 3")
    assert fx.click.await_args.args[1:] == ("left", 2)


@pytest.mark.asyncio
async def test_click_at_maps_image_scale_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.image_scale = 0.5
    click = await tool("click")
    text, _ = await click(x=100, y=50)
    fx.click_at.assert_awaited_once_with(200, 100, "left", 1)
    assert text.startswith("Clicked at (100, 50)")


@pytest.mark.asyncio
async def test_click_disabled_in_firefox(tool: Any, fx: Any) -> None:
    fx.click.side_effect = ElementDisabledError(3)
    click = await tool("click")
    text, _ = await click(3)
    assert "element 3 is disabled, so it cannot be clicked" in text


@pytest.mark.asyncio
async def test_click_stale_in_firefox(tool: Any, firefox_browser_manager: MagicMock) -> None:
    firefox_browser_manager.resolve_ref.side_effect = StaleElementError(3, "it moved")
    click = await tool("click")
    assert (await click(3))[0].startswith("Error: Element 3 is stale")


@pytest.mark.asyncio
async def test_click_no_reaction_note(tool: Any, fx: Any) -> None:
    fx.click.return_value = ActResult(mutations=0, url_changed=False)
    click = await tool("click")
    text, _ = await click(3)
    assert text.endswith(f"\n\n{NO_REACTION}")


@pytest.mark.asyncio
async def test_click_that_navigates_has_no_note(tool: Any, fx: Any) -> None:
    fx.click.return_value = ActResult(mutations=0, url_changed=True)
    click = await tool("click")
    assert NO_REACTION not in (await click(3))[0]


@pytest.mark.asyncio
async def test_type_text_in_firefox(tool: Any, fx: Any, firefox_browser_manager: MagicMock) -> None:
    type_text = await tool("type_text")
    text, _ = await type_text(3, "hello")
    fx.fill.assert_awaited_once_with(firefox_browser_manager.resolve_ref.return_value, "hello")
    assert text.startswith("Typed 'hello' into element 3")


async def test_type_text_converts_dates_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.get_element_map.return_value = {3: {"tag": "input", "type": "date"}}
    type_text = await tool("type_text")
    text, _ = await type_text(element_id=3, text="April 21, 2015")
    fx.fill.assert_awaited_once_with(firefox_browser_manager.resolve_ref.return_value, "2015-04-21")
    assert text.startswith("Typed '2015-04-21'")


@pytest.mark.asyncio
async def test_type_text_non_field_refused_in_firefox(tool: Any, fx: Any) -> None:
    fx.fill.return_value = FillResult("none")
    type_text = await tool("type_text")
    with pytest.raises(RuntimeError, match="is not a text field"):
        await type_text(3, "hello")


@pytest.mark.asyncio
async def test_type_text_disabled_in_firefox(tool: Any, fx: Any) -> None:
    fx.fill.side_effect = ElementDisabledError(3)
    type_text = await tool("type_text")
    assert "cannot be typed into" in (await type_text(3, "x"))[0]


@pytest.mark.asyncio
async def test_type_text_never_logs_text(
    tool: Any, fx: Any, caplog: pytest.LogCaptureFixture
) -> None:
    type_text = await tool("type_text")
    with caplog.at_level(logging.DEBUG):
        await type_text(3, "hunter2")
        fx.fill.side_effect = RuntimeError("boom")
        with pytest.raises(RuntimeError):
            await type_text(3, "hunter2")
    assert "Typing into element 3" in caplog.text
    assert "hunter2" not in caplog.text


@pytest.mark.asyncio
async def test_press_key_in_firefox(tool: Any, fx: Any) -> None:
    press = await tool("press_key")
    text, _ = await press("Enter")
    fx.press.assert_awaited_once_with("Enter")
    assert text.startswith("Pressed key 'Enter'") and "cannot run" not in text


@pytest.mark.asyncio
async def test_press_key_not_emulated_note(tool: Any, fx: Any) -> None:
    fx.press.return_value = False
    press = await tool("press_key")
    text, _ = await press("Control+T")
    assert text.endswith(KEY_NOT_EMULATED.format(key="Control+T"))


@pytest.mark.asyncio
async def test_select_option_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    select = await tool("select_option")
    text, _ = await select(3, "Blue")
    fx.select.assert_awaited_once_with(firefox_browser_manager.resolve_ref.return_value, "Blue")
    assert text.startswith("Selected 'Blue' from element 3 (value is now 'b')")


@pytest.mark.asyncio
async def test_select_option_failure_in_firefox(tool: Any, fx: Any) -> None:
    fx.select.side_effect = RuntimeError("Element 3 has no option matching 'Red'.")
    select = await tool("select_option")
    with pytest.raises(RuntimeError, match="Select option failed: Element 3 has no option"):
        await select(3, "Red")


@pytest.mark.asyncio
async def test_check_checkbox_in_firefox(tool: Any, fx: Any) -> None:
    check = await tool("check_checkbox")
    text, _ = await check(3)
    fx.check.assert_awaited_once()
    assert fx.check.await_args.args[1] is True
    assert text.startswith("Checked element 3 (checked is now True)")


@pytest.mark.asyncio
async def test_check_checkbox_disabled_in_firefox(tool: Any, fx: Any) -> None:
    fx.check.side_effect = ElementDisabledError(3)
    check = await tool("check_checkbox")
    assert "cannot be changed" in (await check(3, check=False))[0]


@pytest.mark.asyncio
async def test_no_shared_tab_on_click_is_returned(
    tool: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.resolve_ref.side_effect = NoSharedTabError()
    click = await tool("click")
    assert await click(3) == WAITING_FOR_TAB


@pytest.mark.asyncio
async def test_wait_for_text_in_firefox(tool: Any, fx: Any) -> None:
    wait_for = await tool("wait_for")
    text, _ = await wait_for(text="Saved")
    fx.wait_for.assert_awaited_once_with(
        text="Saved", selector=None, state="visible", network_idle=False, timeout_ms=10000
    )
    assert text.startswith("Done waiting for text 'Saved' to be visible\n\n")


@pytest.mark.asyncio
async def test_wait_for_timeout_names_what_is_pending(tool: Any, fx: Any) -> None:
    fx.wait_for.return_value = ["selector", "network"]
    wait_for = await tool("wait_for")
    text, _ = await wait_for(
        text="Saved", selector=".spinner", state="hidden", network_idle=True, timeout_seconds=2
    )
    assert fx.wait_for.await_args.kwargs == {
        "text": "Saved",
        "selector": ".spinner",
        "state": "hidden",
        "network_idle": True,
        "timeout_ms": 2000,
    }
    assert text.startswith("Timed out after 2s waiting for selector '.spinner', network idle\n\n")


@pytest.mark.asyncio
async def test_wait_for_without_condition_settles_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    wait_for = await tool("wait_for")
    text, _ = await wait_for(timeout_seconds=3)
    fx.wait_for.assert_not_awaited()
    fx.settle.assert_awaited_once_with(3000)
    assert text.startswith("Done waiting for the page to settle")


@pytest.mark.asyncio
async def test_wait_for_plain_pause_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    wait_for = await tool("wait_for")
    text, _ = await wait_for(seconds=0.01)
    assert text.startswith("Waited 0.01s\n\n")
    fx.wait_for.assert_not_awaited()
    firefox_browser_manager.settle.assert_not_awaited()
    with pytest.raises(RuntimeError, match="seconds is a plain pause"):
        await wait_for(text="x", seconds=1)


@pytest.mark.asyncio
async def test_wait_for_bad_state_in_firefox(tool: Any, fx: Any) -> None:
    wait_for = await tool("wait_for")
    with pytest.raises(RuntimeError, match="state must be one of"):
        await wait_for(text="x", state="gone")
    fx.wait_for.assert_not_awaited()


@pytest.mark.asyncio
async def test_wait_for_failure_in_firefox(tool: Any, fx: Any) -> None:
    fx.wait_for.side_effect = RuntimeError('"[" is not a valid CSS selector.')
    wait_for = await tool("wait_for")
    with pytest.raises(RuntimeError, match=r"Wait for failed: .* not a valid CSS selector"):
        await wait_for(selector="[")


@pytest.mark.asyncio
async def test_wait_for_notices_in_firefox(tool: Any, fx: Any) -> None:
    wait_for = await tool("wait_for")
    fx.wait_for.side_effect = FirefoxRestrictedError("about:reader")
    assert await wait_for(text="x") == RESTRICTED_PAGE.format(url="about:reader")
    fx.wait_for.side_effect = NoSharedTabError()
    assert await wait_for(text="x") == WAITING_FOR_TAB


@pytest.mark.asyncio
async def test_act_runs_every_step_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    ref = firefox_browser_manager.resolve_ref.return_value
    act = await tool("act")
    text, _ = await act(
        [
            {"action": "click", "element_id": 3},
            {"action": "double_click", "element_id": 3},
            {"action": "type", "element_id": 3, "text": "hi"},
            {"action": "select", "element_id": 3, "option": "Blue"},
            {"action": "check", "element_id": 3, "checked": False},
            {"action": "press", "key": "Enter"},
            {"action": "scroll", "direction": "down", "amount": "small"},
            {"action": "navigate", "url": "https://example.com/"},
            {"action": "wait", "seconds": 0.01},
            {"action": "wait_for", "selector": "#done", "timeout_seconds": 2},
        ]
    )
    assert text.split("\n\n")[0] == "\n".join(
        [
            "Ran 10 of 10 step(s), 0 failed:",
            "  1. ok: clicked [3]",
            "  2. ok: double-clicked [3]",
            "  3. ok: typed 'hi' into [3]",
            "  4. ok: selected 'Blue' in [3]",
            "  5. ok: unchecked [3]",
            "  6. ok: pressed Enter",
            "  7. ok: scrolled down 100px",
            "  8. ok: navigated to https://example.com/",
            "  9. ok: waited 10ms",
            "  10. ok: saw selector '#done'",
        ]
    )
    assert [c.args for c in fx.click.await_args_list] == [(ref, "left", 1), (ref, "left", 2)]
    fx.fill.assert_awaited_once_with(ref, "hi")
    fx.select.assert_awaited_once_with(ref, "Blue")
    fx.check.assert_awaited_once_with(ref, False)
    fx.press.assert_awaited_once_with("Enter")
    fx.scroll.assert_awaited_once_with(0, 100)
    fx.goto.assert_awaited_once_with("https://example.com/")
    fx.wait_for.assert_awaited_once_with(text=None, selector="#done", timeout_ms=2000)
    assert NO_REACTION not in text and "cannot run" not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["hover", "drag"])
async def test_act_step_firefox_cannot_do(tool: Any, fx: Any, action: str) -> None:
    act = await tool("act")
    steps = [
        {"action": action, "element_id": 3, "target_id": 4},
        {"action": "click", "element_id": 3},
    ]
    message = STEP_UNAVAILABLE.format(action=action, available=", ".join(FIREFOX_STEP_ACTIONS))
    text, _ = await act(steps)
    assert f"  1. FAILED ({action}): {message}\n  ... 1 remaining step(s) skipped" in text
    fx.click.assert_not_awaited()
    text, _ = await act(steps, stop_on_error=False)
    assert "Ran 2 of 2 step(s), 1 failed:" in text and "  2. ok: clicked [3]" in text


@pytest.mark.asyncio
async def test_act_step_failures_in_firefox(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.resolve_ref.side_effect = [
        StaleElementError(3, "it moved"),
        firefox_browser_manager.resolve_ref.return_value,
        firefox_browser_manager.resolve_ref.return_value,
    ]
    fx.click.side_effect = ElementDisabledError(3)
    fx.fill.return_value = FillResult("none")
    fx.wait_for.return_value = ["text"]
    act = await tool("act")
    with patch.object(config, "allowed_domains", ["example.com"]):
        text, _ = await act(
            [
                {"action": "click", "element_id": 3},
                {"action": "click", "element_id": 3},
                {"action": "type", "element_id": 3, "text": "x"},
                {"action": "wait_for", "text": "Saved", "timeout_seconds": 1},
                {"action": "navigate", "url": "https://evil.test/"},
                {"action": "fly"},
            ],
            stop_on_error=False,
        )
    lines = text.split("\n\n")[0].splitlines()
    assert lines[0] == "Ran 6 of 6 step(s), 6 failed:"
    assert lines[1].startswith("  1. FAILED (click): Element 3 is stale")
    assert lines[2] == "  2. FAILED (click): element 3 is disabled"
    assert lines[3] == "  3. FAILED (type): element 3 is not a text field"
    assert lines[4] == "  4. FAILED (wait_for): timed out after 1000ms waiting for text 'Saved'"
    assert "not in BROWSER_ALLOWED_DOMAINS" in lines[5]
    assert lines[6].startswith("  6. FAILED (fly): unknown action 'fly'")
    fx.goto.assert_not_awaited()


@pytest.mark.asyncio
async def test_act_hides_typed_passwords_in_firefox(
    tool: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.get_element_map.return_value = {3: {"tag": "input", "type": "password"}}
    act = await tool("act")
    text, _ = await act([{"action": "type", "element_id": 3, "text": "hunter2"}])
    assert "typed ******* into [3]" in text and "hunter2" not in text


@pytest.mark.asyncio
async def test_act_reports_firefox_caveats_once(tool: Any, fx: Any) -> None:
    fx.click.return_value = ActResult(mutations=0, url_changed=False)
    fx.press.return_value = False
    act = await tool("act")
    text, _ = await act(
        [
            {"action": "click", "element_id": 3},
            {"action": "click", "element_id": 3},
            {"action": "press", "key": "Control+T"},
        ]
    )
    assert text.count(NO_REACTION) == 1
    assert text.endswith(KEY_NOT_EMULATED.format(key="Control+T"))


@pytest.mark.asyncio
async def test_act_without_shared_tab_runs_nothing(tool: Any, fx: Any) -> None:
    fx.active_tab.side_effect = NoSharedTabError()
    act = await tool("act")
    assert await act([{"action": "click", "element_id": 3}]) == WAITING_FOR_TAB
    fx.click.assert_not_awaited()


@pytest.mark.asyncio
async def test_act_keeps_its_report_when_the_tab_goes_away(
    tool: Any, fx: Any, firefox_browser_manager: MagicMock
) -> None:
    fx.press.side_effect = [True, NoSharedTabError()]
    firefox_browser_manager.screenshot_with_som.side_effect = NoSharedTabError()
    act = await tool("act")
    text = await act(
        [
            {"action": "press", "key": "a"},
            {"action": "press", "key": "b"},
            {"action": "press", "key": "c"},
        ],
        stop_on_error=False,
    )
    assert isinstance(text, str)
    assert text.startswith("Ran 2 of 3 step(s), 1 failed:\n  1. ok: pressed a\n  2. FAILED")
    assert "  ... 1 remaining step(s) skipped" in text
    assert text.endswith(f"\n\n{WAITING_FOR_TAB}")


@pytest.mark.asyncio
async def test_act_on_a_page_firefox_keeps_out(
    tool: Any, firefox_browser_manager: MagicMock
) -> None:
    firefox_browser_manager.screenshot_with_som.side_effect = FirefoxRestrictedError("about:x")
    act = await tool("act")
    text = await act([{"action": "navigate", "url": "https://example.com/doc.pdf"}])
    assert text == (
        "Ran 1 of 1 step(s), 0 failed:\n  1. ok: navigated to https://example.com/doc.pdf"
        f"\n\n{RESTRICTED_PAGE.format(url='about:x')}"
    )


@pytest.mark.asyncio
async def test_act_with_no_steps_in_firefox(tool: Any) -> None:
    act = await tool("act")
    with pytest.raises(RuntimeError, match="steps is empty"):
        await act([])
