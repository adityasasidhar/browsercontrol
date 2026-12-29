"""Keep the hand-written server `instructions` in sync with the registered tools.

Clients that load tool definitions lazily show the agent only this overview, so a tool
missing from it may never be found.
"""

import json
import re

import pytest
from fastmcp import Client, FastMCP

from browsercontrol.config import TOOLSETS
from browsercontrol.server import (
    INSTRUCTIONS,
    SECTION_TOOLSETS,
    TOOLSET_REGISTRARS,
    filter_instructions,
    mcp,
    overview,
)
from browsercontrol.tools._compact_schema import CompactSchemas

TOOL_CALL = re.compile(r"\b(\w+)\(")


def _names(instructions: str | None) -> set[str]:
    return {name for names in overview(instructions or "").values() for name in names}


@pytest.mark.asyncio
async def test_every_registered_tool_is_listed_in_instructions() -> None:
    registered = {tool.name for tool in await mcp.list_tools()}
    listed = _names(mcp.instructions)

    assert registered - listed == set(), "add these tools to the instructions in server.py"
    assert listed - registered == set(), "remove stale tools from the instructions in server.py"


@pytest.mark.asyncio
@pytest.mark.parametrize("toolset", sorted(TOOLSET_REGISTRARS))
async def test_instructions_for_one_toolset_list_exactly_its_tools(toolset: str) -> None:
    """With BROWSER_TOOLSETS narrowed, the agent is told about every offered tool and no other."""
    server = FastMCP("test")
    for register in TOOLSET_REGISTRARS[toolset]:
        register(server)
    registered = {tool.name for tool in await server.list_tools()}
    instructions = filter_instructions(INSTRUCTIONS, {toolset})

    assert _names(instructions) == registered
    # Nor is any other line (the usage notes) allowed to point at a missing tool.
    mentioned = set(TOOL_CALL.findall(instructions)) & _names(INSTRUCTIONS)
    assert mentioned <= registered, f"instructions mention missing tools: {mentioned - registered}"


def test_every_toolset_has_a_line() -> None:
    assert set(SECTION_TOOLSETS.values()) == set(TOOLSET_REGISTRARS) == set(TOOLSETS)
    assert set(overview(INSTRUCTIONS)) == set(TOOLSETS)


def test_all_toolsets_keep_the_full_instructions() -> None:
    assert filter_instructions(INSTRUCTIONS, TOOLSETS) == INSTRUCTIONS


@pytest.mark.asyncio
async def test_the_model_reads_no_more_than_it_needs() -> None:
    """Clients send all of this with every model step, so it has a budget."""
    listed = [
        json.dumps({"name": t.name, "description": t.description, "parameters": t.parameters})
        for t in await mcp.list_tools()
    ]
    assert len(mcp.instructions or "") < 2_200
    assert sum(map(len, listed)) < 23_000


@pytest.mark.asyncio
async def test_optional_parameters_are_listed_plainly_but_still_take_null() -> None:
    server = FastMCP("test")

    @server.tool()
    async def echo(
        size: int | None = None, name: str = "x", either: int | str | None = None
    ) -> str:
        return f"{size} {name} {either}"

    server.add_transform(CompactSchemas())
    async with Client(server) as client:
        properties = (await server.list_tools())[0].parameters["properties"]
        assert properties["size"] == {"type": "integer"}
        assert properties["name"] == {"type": "string", "default": "x"}
        assert len(properties["either"]["anyOf"]) == 3
        result = await client.call_tool("echo", {"size": None})
        assert "None x None" in str(result.content)
