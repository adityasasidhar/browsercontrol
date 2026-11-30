"""Keep the hand-written server `instructions` in sync with the registered tools.

The instructions string is the only tool overview MCP clients receive, so a tool
missing from it is effectively invisible to agents.
"""

import re

import pytest
from fastmcp import FastMCP

from browsercontrol.config import TOOLSETS
from browsercontrol.server import (
    INSTRUCTIONS,
    SECTION_TOOLSETS,
    TOOLSET_REGISTRARS,
    filter_instructions,
    mcp,
)

LISTED_TOOL = re.compile(r"^- (\w+)\(([^)]*)\)", re.MULTILINE)


def _listed_tools() -> dict[str, list[str]]:
    assert mcp.instructions is not None
    return {
        name: [arg.strip() for arg in args.split(",") if arg.strip()]
        for name, args in LISTED_TOOL.findall(mcp.instructions)
    }


@pytest.mark.asyncio
async def test_every_registered_tool_is_listed_in_instructions() -> None:
    registered = {tool.name for tool in await mcp.list_tools()}
    listed = set(_listed_tools())

    assert registered - listed == set(), "add these tools to the instructions in server.py"
    assert listed - registered == set(), "remove stale tools from the instructions in server.py"


@pytest.mark.asyncio
async def test_listed_parameters_match_tool_signatures() -> None:
    listed = _listed_tools()
    mismatches = {
        tool.name: (list(tool.parameters.get("properties", {})), listed[tool.name])
        for tool in await mcp.list_tools()
        if tool.name in listed and list(tool.parameters.get("properties", {})) != listed[tool.name]
    }

    assert not mismatches, f"(actual, listed) parameters differ: {mismatches}"


@pytest.mark.asyncio
@pytest.mark.parametrize("toolset", sorted(TOOLSET_REGISTRARS))
async def test_instructions_for_one_toolset_list_exactly_its_tools(toolset: str) -> None:
    """With BROWSER_TOOLSETS narrowed, the agent is told about every offered tool and no other."""
    server = FastMCP("test")
    for register in TOOLSET_REGISTRARS[toolset]:
        register(server)
    registered = {tool.name for tool in await server.list_tools()}
    instructions = filter_instructions(INSTRUCTIONS, {toolset})
    listed = {name for name, _ in LISTED_TOOL.findall(instructions)}

    assert listed == registered
    # Nor is any other line (the feature list) allowed to point at a missing tool.
    every_tool = {name for name, _ in LISTED_TOOL.findall(INSTRUCTIONS)}
    mentioned = set(re.findall(r"\b(\w+)\(", instructions)) & every_tool
    assert mentioned <= registered, f"instructions mention missing tools: {mentioned - registered}"
    assert "set_response_mode" in instructions or "results to save tokens" not in instructions


def test_every_toolset_has_a_section() -> None:
    assert set(SECTION_TOOLSETS.values()) == set(TOOLSET_REGISTRARS) == set(TOOLSETS)
    headings = {block.split("\n", 1)[0] for block in INSTRUCTIONS.split("\n\n")}
    assert set(SECTION_TOOLSETS) <= headings


def test_all_toolsets_keep_the_full_instructions() -> None:
    assert filter_instructions(INSTRUCTIONS, TOOLSETS) == INSTRUCTIONS
