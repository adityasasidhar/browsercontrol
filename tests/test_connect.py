"""The connect tool: attach to your own Chrome over CDP or to Firefox through the extension."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import FastMCP

from browsercontrol.config import config
from browsercontrol.firefox.messages import WAITING_FOR_TAB
from browsercontrol.firefox.mode import FirefoxConnectStatus
from browsercontrol.tools.sessions import register_session_tools


async def _connect(manager: MagicMock) -> Any:
    mcp = FastMCP("test")
    register_session_tools(mcp)
    tool = await mcp.get_tool("connect")
    assert tool is not None
    return tool.fn


@pytest.fixture
def mgr(mock_browser_manager: MagicMock) -> Any:
    mock_browser_manager.connect_over_cdp = AsyncMock()
    mock_browser_manager.connect_firefox = AsyncMock(
        return_value=FirefoxConnectStatus(None, False, None)
    )
    mock_browser_manager.disconnect_firefox = AsyncMock()
    mock_browser_manager.cdp_url = None
    with patch("browsercontrol.tools.sessions.browser", mock_browser_manager):
        yield mock_browser_manager


@pytest.mark.asyncio
async def test_connect_chrome_attaches_over_cdp(mgr: MagicMock) -> None:
    tool = await _connect(mgr)
    text, _ = await tool(cdp_url="http://localhost:9222")
    mgr.connect_over_cdp.assert_awaited_once_with("http://localhost:9222")
    assert text.startswith("Attached to Chrome at http://localhost:9222")


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", ["firefox", "chromium"])
async def test_connect_firefox_ignores_browser_engine(mgr: MagicMock, engine: str) -> None:
    tool = await _connect(mgr)
    with patch.object(config, "engine", engine):
        await tool(browser="firefox")
    mgr.connect_firefox.assert_awaited_once()
    mgr.connect_over_cdp.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_firefox_returns_pairing_code_when_unpaired(mgr: MagicMock) -> None:
    mgr.connect_firefox.return_value = FirefoxConnectStatus("123456", False, None)
    tool = await _connect(mgr)
    result = await tool(browser="firefox")
    assert isinstance(result, str)
    assert "Pairing code: 123-456" in result


@pytest.mark.asyncio
async def test_connect_firefox_waits_for_shared_tab(mgr: MagicMock) -> None:
    tool = await _connect(mgr)
    assert await tool(browser="firefox") == WAITING_FOR_TAB


@pytest.mark.asyncio
async def test_connect_firefox_with_shared_tab_returns_screenshot(mgr: MagicMock) -> None:
    mgr.connect_firefox.return_value = FirefoxConnectStatus(None, True, "Mail")
    tool = await _connect(mgr)
    text, image = await tool(browser="firefox")
    assert text.startswith("Attached to Firefox tab 'Mail'\n\n")
    assert image is not None


@pytest.mark.asyncio
async def test_connect_firefox_rejects_cdp_url(mgr: MagicMock) -> None:
    tool = await _connect(mgr)
    with pytest.raises(ValueError, match="applies only"):
        await tool(browser="firefox", cdp_url="http://x:1")
    mgr.connect_firefox.assert_not_awaited()


@pytest.mark.asyncio
async def test_disconnect_detaches_firefox(mgr: MagicMock) -> None:
    mgr.firefox = MagicMock()
    tool = await _connect(mgr)
    result = await tool(disconnect=True)
    mgr.disconnect_firefox.assert_awaited_once()
    mgr.connect_over_cdp.assert_not_awaited()
    assert isinstance(result, str) and "Detached from Firefox" in result


@pytest.mark.asyncio
async def test_disconnect_detaches_chrome(mgr: MagicMock) -> None:
    mgr.cdp_url = "http://localhost:9222"
    tool = await _connect(mgr)
    text, _ = await tool(disconnect=True)
    mgr.connect_over_cdp.assert_awaited_once_with(None)
    assert text.startswith("Detached from Chrome")


@pytest.mark.asyncio
async def test_connect_firefox_port_in_use_is_reported(mgr: MagicMock) -> None:
    from browsercontrol.firefox.bridge import PortInUseError

    mgr.connect_firefox.side_effect = PortInUseError("Port 9233 is in use, probably by another")
    tool = await _connect(mgr)
    with pytest.raises(RuntimeError, match="Port 9233 is in use"):
        await tool(browser="firefox")
