"""BROWSER_TOOL_LOADING=on-demand: a short tool list, with everything still reachable."""

import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from unittest.mock import MagicMock, patch

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.utilities.types import Image

from browsercontrol.config import Config
from browsercontrol.resources import SessionBindingMiddleware, current_client
from browsercontrol.server import INSTRUCTIONS, TOOLSET_REGISTRARS
from browsercontrol.session import Session
from browsercontrol.tools import _summary
from browsercontrol.tools._firefox_mode import FirefoxModeMiddleware
from browsercontrol.tools._on_demand import (
    CALL_TOOL,
    INSTRUCTIONS_NOTE,
    PINNED_TOOLS,
    SEARCH_TOOL,
    add_note,
    load_on_demand,
)


async def _server() -> tuple[FastMCP, set[str]]:
    server = FastMCP("test")
    for registrars in TOOLSET_REGISTRARS.values():
        for register in registrars:
            register(server)
    names = {tool.name for tool in await server.list_tools()}
    assert load_on_demand(server, names)
    return server, names


@pytest.fixture
async def client() -> AsyncIterator[Client]:
    server, _ = await _server()
    async with Client(server) as connected:
        yield connected


async def test_lists_only_the_everyday_tools_and_search(client: Client) -> None:
    listed = {tool.name: tool for tool in await client.list_tools()}
    assert set(listed) == PINNED_TOOLS | {SEARCH_TOOL, CALL_TOOL}
    _, every = await _server()
    assert every >= PINNED_TOOLS, "a pinned tool was renamed or removed"
    for name in every - PINNED_TOOLS:
        assert name in (listed[SEARCH_TOOL].description or "")


@pytest.mark.parametrize(
    ("query", "tool"),
    [
        ("mock a network response", "mock_route"),
        ("emulate dark mode or a phone", "emulate"),
        ("read console errors", "get_console_logs"),
        ("cookies", "cookies"),
        ("hover", "hover"),
        ("upload a file", "upload_file"),
        ("run javascript", "run_javascript"),
        ("check a checkbox", "check_checkbox"),
        ("connect to my chrome or firefox", "connect"),
    ],
)
async def test_search_finds_hidden_tools(client: Client, query: str, tool: str) -> None:
    found = (await client.call_tool(SEARCH_TOOL, {"query": query})).content[0].text
    assert f"### {tool}\n" in found


async def test_call_tool_refuses_unknown_tools(client: Client) -> None:
    with pytest.raises(ToolError, match="Unknown tool"):
        await client.call_tool(CALL_TOOL, {"name": "nope", "arguments": {}})


async def test_nothing_to_hide_leaves_the_list_alone() -> None:
    server = FastMCP("test")
    assert not load_on_demand(server, {"click", "navigate"})
    assert await server.list_tools() == []


async def test_proxied_calls_keep_the_session_and_the_image_rules() -> None:
    server = FastMCP("test")
    manager = MagicMock(session=Session("default"))

    async def ensure_client_session(client: str) -> None:
        manager.seen.append(client)

    manager.seen = []
    manager.ensure_client_session = ensure_client_session

    @server.tool()
    async def hidden(value: int, with_image: bool) -> tuple[str, Image]:
        """A tool that is not pinned."""
        if not with_image:
            _summary._omit_image.get()[0] = True
        data = b"png" if with_image else b""
        return f"{current_client.get()}:{value}", Image(data=data, format="png")

    server.add_middleware(SessionBindingMiddleware())
    server.add_middleware(_summary.ImageOmissionMiddleware())
    load_on_demand(server, {"hidden"})
    with patch("browsercontrol.resources.browser", manager):
        async with Client(server) as connected:
            direct, shown, omitted = [
                await connected.call_tool(name, arguments)
                for name, arguments in (
                    ("hidden", {"value": 1, "with_image": True}),
                    (CALL_TOOL, {"name": "hidden", "arguments": {"value": 1, "with_image": True}}),
                    (CALL_TOOL, {"name": "hidden", "arguments": {"value": 1, "with_image": False}}),
                )
            ]
    assert [block.type for block in shown.content] == ["text", "image"]
    assert shown.content[0].text == direct.content[0].text
    assert [block.type for block in omitted.content] == ["text"]
    assert len(set(manager.seen)) == 1


async def test_firefox_mode_checks_the_tool_behind_the_proxy() -> None:
    server, _ = await _server()
    server.add_middleware(FirefoxModeMiddleware())
    with patch("browsercontrol.tools._firefox_mode.browser", MagicMock(firefox=object())):
        async with Client(server) as connected:
            await connected.call_tool(SEARCH_TOOL, {"query": "cookies"})
            with pytest.raises(ToolError, match="cookies"):
                await connected.call_tool(CALL_TOOL, {"name": "cookies", "arguments": {}})


def test_note_goes_before_the_tool_sections() -> None:
    noted = add_note(INSTRUCTIONS)
    assert noted.index(INSTRUCTIONS_NOTE) < noted.index("\nTools:\n")
    assert noted.replace(f"\n\n{INSTRUCTIONS_NOTE}", "") == INSTRUCTIONS
    assert add_note("Short.") == f"Short.\n\n{INSTRUCTIONS_NOTE}"


def test_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BROWSER_TOOL_LOADING", raising=False)
    assert Config.from_env().tool_loading == "all"
    monkeypatch.setenv("BROWSER_TOOL_LOADING", "On-Demand")
    assert Config.from_env().tool_loading == "on-demand"


def test_server_applies_the_setting() -> None:
    script = (
        "import asyncio, json; from browsercontrol.server import mcp;"
        "tools = asyncio.run(mcp.list_tools());"
        "print(json.dumps([[t.name for t in tools], mcp.instructions]))"
    )
    env = {**os.environ, "BROWSER_TOOL_LOADING": "on-demand", "LOG_LEVEL": "ERROR"}
    result = subprocess.run(
        [sys.executable, "-c", script], env=env, capture_output=True, text=True, check=True
    )
    names, instructions = json.loads(result.stdout)
    assert set(names) == PINNED_TOOLS | {SEARCH_TOOL, CALL_TOOL}
    assert INSTRUCTIONS_NOTE in instructions
