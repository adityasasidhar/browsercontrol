"""Refuse the tools that cannot work while the agent is attached to the user's Firefox."""

from collections.abc import Awaitable
from typing import Any, TypeVar

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

from browsercontrol.browser import browser
from browsercontrol.firefox.messages import REFUSED_TOOL
from browsercontrol.firefox.tab import FirefoxRestrictedError, NoSharedTabError

T = TypeVar("T")

# Situations the user resolves in Firefox: reported as the tool's result, not as an error.
FIREFOX_NOTICES = (NoSharedTabError, FirefoxRestrictedError)

# The Firefox-capable tools, plus connect (to disconnect) and set_response_mode (a setting).
FIREFOX_TOOLS = frozenset(
    {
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
        "connect",
        "set_response_mode",
    }
)


class FirefoxModeMiddleware(Middleware):
    """While attached to Firefox, refuse every tool outside ``FIREFOX_TOOLS`` with one message."""

    async def on_call_tool(
        self, context: MiddlewareContext[Any], call_next: CallNext[Any, Any]
    ) -> Any:
        name = getattr(context.message, "name", "")
        if browser.firefox is not None and name not in FIREFOX_TOOLS:
            available = ", ".join(sorted(FIREFOX_TOOLS))
            raise ToolError(REFUSED_TOOL.format(tool=name, available=available))
        return await call_next(context)


async def firefox_call(call: Awaitable[T]) -> T | str:
    """Run a tool's Firefox path; no shared tab, or a page Firefox keeps out, becomes the result."""
    try:
        return await call
    except FIREFOX_NOTICES as e:
        return str(e)
