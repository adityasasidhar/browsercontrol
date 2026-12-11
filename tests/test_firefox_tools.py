"""The Firefox branches of the tools, against a stubbed attachment (``firefox_browser_manager``)."""

from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import FastMCP

from browsercontrol.config import config
from browsercontrol.elements import StaleElementError
from browsercontrol.firefox.messages import (
    ARIA_UNAVAILABLE,
    FULL_PAGE_UNAVAILABLE,
    RESTRICTED_PAGE,
    WAITING_FOR_TAB,
)
from browsercontrol.firefox.tab import FirefoxRestrictedError, NoSharedTabError
from browsercontrol.tools.content import register_content_tools
from browsercontrol.tools.navigation import register_navigation_tools
from browsercontrol.tools.search import _format_matches, register_search_tools
from browsercontrol.tools.tabs import register_tab_tools

MODULES: dict[str, tuple[str, Callable[[FastMCP], None]]] = {
    "navigate": ("navigation", register_navigation_tools),
    "scroll": ("navigation", register_navigation_tools),
    "find": ("search", register_search_tools),
    "get_page_content": ("content", register_content_tools),
    "screenshot": ("content", register_content_tools),
    "tabs": ("tabs", register_tab_tools),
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
    return firefox_browser_manager.firefox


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
