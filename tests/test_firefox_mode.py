"""Firefox mode: the manager while attached to the user's Firefox, and the tool guard."""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import urlparse

import pytest
from fastmcp import Client, FastMCP

from browsercontrol.browser import BrowserManager
from browsercontrol.config import config
from browsercontrol.firefox.attachment import FirefoxAttachment
from browsercontrol.firefox.mode import FirefoxModeError
from browsercontrol.tools._firefox_mode import FIREFOX_TOOLS, FirefoxModeMiddleware
from browsercontrol.tools._summary import get_screenshot_with_summary
from tests.firefox_fakes import FakeBridge


def _guarded_server() -> FastMCP:
    mcp = FastMCP("test")
    mcp.add_middleware(FirefoxModeMiddleware())

    @mcp.tool()
    async def get_console_logs() -> str:
        return "logs"

    @mcp.tool()
    async def set_response_mode(mode: str) -> str:
        return mode

    return mcp


@pytest.fixture
def attached_manager() -> BrowserManager:
    mgr = BrowserManager()
    mgr.firefox = FirefoxAttachment(FakeBridge())  # type: ignore[arg-type]
    return mgr


@pytest.fixture
def firefox_settings(tmp_path: Path) -> Iterator[None]:
    """A free port and a private pairing file, so tests never touch the real ones."""
    with (
        patch.object(config, "firefox_port", 0),
        patch.object(config, "firefox_pairing_file", tmp_path / "pairing.json"),
    ):
        yield


@pytest.mark.asyncio
async def test_refuses_tools_outside_allowlist_in_firefox_mode(
    attached_manager: BrowserManager,
) -> None:
    with patch("browsercontrol.tools._firefox_mode.browser", attached_manager):
        async with Client(_guarded_server()) as client:
            result = await client.call_tool("get_console_logs", {}, raise_on_error=False)
    assert result.is_error
    text = result.content[0].text  # type: ignore[union-attr]
    assert "get_console_logs is not available while attached to Firefox" in text
    assert "connect(disconnect=True)" in text


@pytest.mark.asyncio
async def test_allows_listed_tools_in_firefox_mode(attached_manager: BrowserManager) -> None:
    with patch("browsercontrol.tools._firefox_mode.browser", attached_manager):
        async with Client(_guarded_server()) as client:
            result = await client.call_tool("set_response_mode", {"mode": "text"})
    assert not result.is_error


@pytest.mark.asyncio
async def test_passthrough_when_not_attached() -> None:
    with patch("browsercontrol.tools._firefox_mode.browser", BrowserManager()):
        async with Client(_guarded_server()) as client:
            result = await client.call_tool("get_console_logs", {})
    assert not result.is_error


@pytest.mark.asyncio
async def test_ensure_started_does_not_launch_playwright_in_firefox_mode(
    attached_manager: BrowserManager,
) -> None:
    await attached_manager.ensure_started()
    assert attached_manager._playwright is None


def test_page_raises_in_firefox_mode(attached_manager: BrowserManager) -> None:
    with pytest.raises(FirefoxModeError, match="attached to Firefox"):
        _ = attached_manager.page


@pytest.mark.asyncio
async def test_summary_uses_current_url(mock_browser_manager: MagicMock) -> None:
    mock_browser_manager.response_mode = "text"
    mock_browser_manager.current_url = "https://ff.example"
    mock_browser_manager.screenshot_with_som = AsyncMock(return_value=(b"", {}))
    mock_browser_manager.page = MagicMock(url="https://wrong.example")
    _, summary = await get_screenshot_with_summary(mock_browser_manager)

    tokens = [token.strip("()[]{}<>,.;:!?'\"") for token in summary.split()]
    parsed_urls = [urlparse(token) for token in tokens if token.startswith(("http://", "https://"))]
    assert any(
        parsed.scheme == "https" and parsed.hostname == "ff.example" for parsed in parsed_urls
    )


@pytest.mark.asyncio
async def test_isolate_clients_skipped_in_firefox_mode(attached_manager: BrowserManager) -> None:
    with patch.object(config, "isolate_clients", True):
        await attached_manager.ensure_client_session("c1")
    assert "c1" not in attached_manager._bindings


@pytest.mark.asyncio
async def test_current_url_and_tab_follow_the_shared_tab(attached_manager: BrowserManager) -> None:
    assert attached_manager.firefox is not None
    fake = attached_manager.firefox.bridge
    assert isinstance(fake, FakeBridge)
    fake.emit({"event": "tabShared", "tabId": 4, "title": "Mail", "url": "https://mail.example/"})
    assert attached_manager.current_url == "https://mail.example/"
    assert attached_manager.tab.key == ("firefox", 4)


@pytest.mark.asyncio
async def test_settle_goes_to_firefox(attached_manager: BrowserManager) -> None:
    assert attached_manager.firefox is not None
    fake = attached_manager.firefox.bridge
    assert isinstance(fake, FakeBridge)
    fake.emit({"event": "tabShared", "tabId": 4, "url": "https://a/"})
    attached_manager.drain_notices()
    await attached_manager.settle(700)
    assert fake.calls[-1] == ("settle", {"tabId": 4, "timeoutMs": 700})


@pytest.mark.asyncio
async def test_drain_notices_reports_unshared_tab(attached_manager: BrowserManager) -> None:
    assert attached_manager.firefox is not None
    fake = attached_manager.firefox.bridge
    assert isinstance(fake, FakeBridge)
    fake.emit({"event": "tabShared", "tabId": 4, "title": "Mail", "url": "https://a/"})
    attached_manager.drain_notices()
    fake.emit({"event": "tabUnshared", "tabId": 4})
    assert attached_manager.drain_notices() == [
        "Firefox tab 'Mail' is no longer shared with the agent."
    ]


@pytest.mark.asyncio
@pytest.mark.usefixtures("firefox_settings")
async def test_connect_firefox_stops_playwright_and_returns_code_when_unpaired() -> None:
    mgr = BrowserManager()
    playwright = AsyncMock()
    mgr._playwright = playwright
    mgr._started = True
    try:
        status = await mgr.connect_firefox()
        assert status.pairing_code and len(status.pairing_code) == 6
        assert not status.tab_shared and status.title is None
        playwright.stop.assert_awaited_once()
        assert mgr._playwright is None and mgr.firefox is not None
        assert mgr.firefox.bridge.connected is False
    finally:
        await mgr.stop()


@pytest.mark.asyncio
@pytest.mark.usefixtures("firefox_settings")
async def test_connect_firefox_offers_code_when_paired_extension_stays_away() -> None:
    # A paired server with no extension within the wait: the extension may have lost its
    # secret (reinstalled), so the result still carries a code to pair again.
    (config.firefox_pairing_file).write_text('{"secret": "s"}')
    mgr = BrowserManager()
    try:
        with patch("browsercontrol.firefox.mode.ALREADY_SHARING_WAIT_S", 0.1):
            status = await mgr.connect_firefox()
        assert status.pairing_code and not status.tab_shared
    finally:
        await mgr.stop()


@pytest.mark.asyncio
async def test_connect_firefox_reports_an_already_shared_tab(
    attached_manager: BrowserManager,
) -> None:
    assert attached_manager.firefox is not None
    fake = attached_manager.firefox.bridge
    assert isinstance(fake, FakeBridge)
    fake.pairing = MagicMock(is_paired=True)  # type: ignore[attr-defined]
    fake.emit({"event": "tabShared", "tabId": 4, "title": "Mail", "url": "https://a/"})
    status = await attached_manager.connect_firefox()
    assert status == (None, True, "Mail")


@pytest.mark.asyncio
async def test_connected_without_tab_waits_without_code(attached_manager: BrowserManager) -> None:
    assert attached_manager.firefox is not None
    fake = attached_manager.firefox.bridge
    assert isinstance(fake, FakeBridge)
    fake.pairing = MagicMock(is_paired=True)  # type: ignore[attr-defined]
    with patch("browsercontrol.firefox.mode.ALREADY_SHARING_WAIT_S", 0.1):
        status = await attached_manager.connect_firefox()
    assert status == (None, False, None)


@pytest.mark.asyncio
async def test_disconnect_returns_to_managed_browser_lazily(
    attached_manager: BrowserManager,
) -> None:
    assert attached_manager.firefox is not None
    bridge = attached_manager.firefox.bridge
    await attached_manager.disconnect_firefox()
    assert attached_manager.firefox is None and not attached_manager.is_started
    assert bridge.connected is False


@pytest.mark.asyncio
async def test_stop_also_disconnects_firefox(attached_manager: BrowserManager) -> None:
    await attached_manager.stop()
    assert attached_manager.firefox is None


def test_allowlist_is_exact() -> None:
    assert {
        "navigate",
        "scroll",
        "find",
        "click",
        "type_text",
        "press_key",
        "select_option",
        "check_checkbox",
        "get_page_content",
        "screenshot",
        "tabs",
        "wait_for",
        "act",
        "connect",
        "set_response_mode",
    } == FIREFOX_TOOLS


@pytest.mark.asyncio
async def test_a_tab_shared_since_the_last_call_is_listed(attached_manager: BrowserManager) -> None:
    """Tools apply the extension's tab events before acting, not only when they screenshot."""
    from browsercontrol.tools.tabs import register_tab_tools

    assert attached_manager.firefox is not None
    fake = attached_manager.firefox.bridge
    assert isinstance(fake, FakeBridge)
    fake.answers["tabs.list"] = {
        "tabs": [{"tabId": 4, "title": "Mail", "url": "https://mail.example/", "active": True}]
    }
    fake.emit({"event": "tabShared", "tabId": 4, "title": "Mail", "url": "https://mail.example/"})
    mcp = FastMCP("test")
    register_tab_tools(mcp)
    tool = await mcp.get_tool("tabs")
    assert tool is not None
    with patch("browsercontrol.tools.tabs.browser", attached_manager):
        listing = await tool.fn()
    assert listing == "Open Tabs:\n* [0] Mail - https://mail.example/"
