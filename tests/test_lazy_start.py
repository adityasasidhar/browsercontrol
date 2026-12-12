"""The browser starts on the first tool call, never while the client is connecting.

MCP clients give a server a fixed time to answer the handshake (30 s in Claude Code), and a
server that misses it stays unavailable for the whole session. Launching a browser can take
longer than that: after a Playwright upgrade it downloads a new build, and a profile another
server holds sends it down the fallback path.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import Client

from browsercontrol.browser import DEFAULT_SESSION, BrowserManager
from browsercontrol.server import mcp


@pytest.mark.asyncio
async def test_connecting_does_not_wait_for_the_browser() -> None:
    manager = MagicMock(start=AsyncMock(), stop=AsyncMock())
    with patch("browsercontrol.server.browser", manager):
        async with Client(mcp) as client:
            await client.list_tools()

    manager.start.assert_not_awaited()
    manager.stop.assert_awaited_once()


@pytest.mark.asyncio
async def test_parallel_first_calls_launch_the_browser_once() -> None:
    """A second launch would find the profile locked and fall back to downloading a browser."""
    manager = BrowserManager()

    async def slow_start() -> None:
        await asyncio.sleep(0.01)
        manager._started = True
        manager._sessions[DEFAULT_SESSION].context = MagicMock()

    manager.start = AsyncMock(side_effect=slow_start)

    await asyncio.gather(*(manager.ensure_started() for _ in range(3)))
    manager.start.assert_awaited_once()
