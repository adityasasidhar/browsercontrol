"""On-demand tool loading: list the everyday tools and let the agent search for the rest.

Every listed tool costs the agent context on each request, and most tasks need few of them.
With ``BROWSER_TOOL_LOADING=on-demand`` the server lists ``PINNED_TOOLS`` plus two extra
tools: ``search_tools`` returns the parameters of the unlisted tools that match a query, and
``call_tool`` runs one. A proxied call goes through the middleware again under the tool's own
name, so sessions, response modes, and the Firefox refusals apply to it as to a direct call.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastmcp.server.transforms.search import BM25SearchTransform
from fastmcp.server.transforms.search.base import serialize_tools_for_output_markdown

if TYPE_CHECKING:
    from collections.abc import Iterable

    from fastmcp import FastMCP
    from fastmcp.tools import Tool

SEARCH_TOOL = "search_tools"
CALL_TOOL = "call_tool"

# What ordinary browsing needs. The agent should rarely have to search in the middle of a task.
PINNED_TOOLS = frozenset(
    {
        "navigate",
        "scroll",
        "find",
        "click",
        "type_text",
        "press_key",
        "select_option",
        "drag",
        "act",
        "wait_for",
        "get_page_content",
        "screenshot",
        "tabs",
    }
)

INSTRUCTIONS_NOTE = f"""Tools named below that are not in your tool list are still available: run them with
{CALL_TOOL}(name, arguments). {SEARCH_TOOL}(query) returns their full parameters."""


class OnDemandTools(BM25SearchTransform):
    """FastMCP's tool search, telling the agent which tools it can reach."""

    def __init__(self, hidden: Iterable[str]) -> None:
        super().__init__(
            max_results=3,
            always_visible=sorted(PINNED_TOOLS),
            search_tool_name=SEARCH_TOOL,
            call_tool_name=CALL_TOOL,
            search_result_serializer=serialize_tools_for_output_markdown,
        )
        self._hidden = ", ".join(sorted(hidden))

    def _make_search_tool(self) -> Tool:
        description = (
            "Get the parameters of browser tools that are not in your tool list, by name or by "
            f"what you need to do. Then run one with {CALL_TOOL}. Available: {self._hidden}."
        )
        return super()._make_search_tool().model_copy(update={"description": description})

    def _make_call_tool(self) -> Tool:
        description = (
            f"Run a browser tool that is not in your tool list. Use {SEARCH_TOOL} first if you "
            "do not know its parameters."
        )
        return super()._make_call_tool().model_copy(update={"description": description})


def load_on_demand(mcp: FastMCP, names: Iterable[str]) -> bool:
    """Hide the unpinned tools among ``names`` behind search. False if there are none to hide."""
    hidden = set(names) - PINNED_TOOLS
    if not hidden:
        return False
    mcp.add_transform(OnDemandTools(hidden))
    return True


def add_note(instructions: str) -> str:
    """Tell the agent how to run unlisted tools, just before the instructions name them."""
    head, separator, sections = instructions.partition("\n\nTools:\n")
    if not separator:
        return f"{instructions}\n\n{INSTRUCTIONS_NOTE}"
    return f"{head}\n\n{INSTRUCTIONS_NOTE}{separator}{sections}"
