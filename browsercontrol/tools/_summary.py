"""Annotated screenshot + element summary shared by every tool module."""

from contextvars import ContextVar
from typing import Any

from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.utilities.types import Image
from mcp.types import ImageContent

from browsercontrol.browser import BrowserManager
from browsercontrol.config import config
from browsercontrol.elements import ElementError
from browsercontrol.output import diff_elements, element_label
from browsercontrol.page_text import MAX_CHARS, MAX_CHARS_WITHOUT_IMAGE, format_text

MAX_SUMMARY_ELEMENTS = 30
# Without an image the list is all the agent sees, so it may run longer.
MAX_TEXT_SUMMARY_ELEMENTS = 100
MAX_REMOVED_LINES = 10

# Set per tool call by ImageOmissionMiddleware. A tool result whose screenshot
# the response mode skipped sets it, and the middleware drops the empty image.
_omit_image: ContextVar[list[bool] | None] = ContextVar("bc_omit_image", default=None)


def format_element_summary(
    elem_map: dict[int, dict[str, Any]], limit: int = MAX_SUMMARY_ELEMENTS
) -> str:
    """Render the element map as one line per element, capped at ``limit``."""
    summary_lines = [f"Found {len(elem_map)} interactive elements:"]
    for eid, elem in list(elem_map.items())[:limit]:
        summary_lines.append(f"  [{eid}] {element_label(elem)}")

    if len(elem_map) > limit:
        summary_lines.append(f"  ... and {len(elem_map) - limit} more")

    return "\n".join(summary_lines)


def _diff_summary(previous: dict[int, dict[str, Any]], elem_map: dict[int, dict[str, Any]]) -> str:
    """Only what changed: IDs are stable, so every other element keeps its number."""
    added, removed = diff_elements(previous, elem_map)
    unchanged = len(elem_map) - len(added)
    lines = [
        f"{len(elem_map)} interactive elements: {len(added)} new, {len(removed)} gone, "
        f"{unchanged} unchanged (same IDs as before)."
    ]
    new = [eid for eid in elem_map if eid in added]
    for eid in new[:MAX_TEXT_SUMMARY_ELEMENTS]:
        lines.append(f"+ [{eid}] {element_label(elem_map[eid])}")
    if len(new) > MAX_TEXT_SUMMARY_ELEMENTS:
        lines.append(f"+ ... and {len(new) - MAX_TEXT_SUMMARY_ELEMENTS} more new")
    for gone in removed[:MAX_REMOVED_LINES]:
        lines.append(f"- {gone}")
    if len(removed) > MAX_REMOVED_LINES:
        lines.append(f"- ... and {len(removed) - MAX_REMOVED_LINES} more gone")
    return "\n".join(lines)


def _text_summary(
    mode: str,
    url: Any,
    previous: dict[int, dict[str, Any]],
    elem_map: dict[int, dict[str, Any]],
) -> str:
    """The summary for a result that carries no image."""
    if mode == "image":  # Skipped by only_if_changed.
        return (
            f"No new screenshot: the {len(elem_map)} interactive elements look the same as in "
            "the last one, with the same IDs. Call screenshot() if other content changed."
        )
    if mode == "none":
        return (
            f"Found {len(elem_map)} interactive elements. No screenshot or element list "
            "(response mode 'none'); call screenshot() to see them."
        )
    lines = [f"No screenshot (response mode '{mode}'); call screenshot() to look."]
    if isinstance(url, str) and url:
        lines.append(f"Page: {url}")
    if mode == "diff":
        lines.append(_diff_summary(previous, elem_map))
    else:
        lines.append(format_element_summary(elem_map, MAX_TEXT_SUMMARY_ELEMENTS))
    return "\n".join(lines)


async def get_screenshot_with_summary(
    manager: BrowserManager, force_image: bool = False, only_if_changed: bool = False
) -> tuple[Image, str]:
    """Take an annotated SoM screenshot and summarize its elements.

    The response mode (set_response_mode, else BROWSER_RESPONSE_MODE) decides whether
    the result carries the image; ``force_image`` always includes it, and
    ``only_if_changed`` leaves it out while the elements look as they last did (for tools
    that read the page rather than act on it). The manager is
    passed in (rather than imported here) so each tool module uses its own ``browser``
    reference, which is what tests patch.
    """
    # The map the agent last saw, before this call replaces it.
    previous = manager.shown_element_map()
    previous = previous if isinstance(previous, dict) else {}
    screenshot_bytes, elem_map = await manager.screenshot_with_som(
        force_image=force_image, only_if_changed=only_if_changed
    )
    image = Image(data=screenshot_bytes, format=config.image_format)
    if screenshot_bytes:
        summary = format_element_summary(elem_map)
    else:
        mode = manager.response_mode
        summary = _text_summary(
            mode if isinstance(mode, str) else "text", manager.current_url, previous, elem_map
        )
        holder = _omit_image.get()
        if holder is not None:
            holder[0] = True
    unread = manager.page_text()
    if isinstance(unread, tuple):
        limit = MAX_CHARS if screenshot_bytes else MAX_CHARS_WITHOUT_IMAGE
        if text := format_text(unread[0], limit, first=unread[1]):
            summary += "\n\n" + text
    # Dialogs and downloads happen outside any tool's view; report them here so
    # the agent learns about them with its next screenshot.
    notices = manager.drain_notices()
    if isinstance(notices, list) and notices:
        summary = "\n".join(f"Notice: {n}" for n in notices) + "\n\n" + summary
    return image, summary


class ImageOmissionMiddleware(Middleware):
    """Drop the placeholder image from results whose response mode skipped the screenshot."""

    async def on_call_tool(
        self, context: MiddlewareContext[Any], call_next: CallNext[Any, Any]
    ) -> Any:
        holder = [False]
        token = _omit_image.set(holder)
        try:
            result = await call_next(context)
        finally:
            _omit_image.reset(token)
        content = getattr(result, "content", None)
        if holder[0] and isinstance(content, list):
            result.content = [
                block
                for block in content
                if not (isinstance(block, ImageContent) and not block.data)
            ]
        return result


async def element_error_result(manager: BrowserManager, error: ElementError) -> tuple[str, Image]:
    """Report an unknown or stale element ID alongside a fresh screenshot to retry from."""
    image, summary = await get_screenshot_with_summary(manager)
    return f"Error: {error}\n\n{summary}", image


async def disabled_result(
    manager: BrowserManager, element_id: int, action: str
) -> tuple[str, Image]:
    """Report that an element is disabled instead of waiting out the action timeout on it."""
    image, summary = await get_screenshot_with_summary(manager)
    return (
        f"Error: element {element_id} is disabled, so it cannot be {action}. "
        "It may need other input first (for example a required form field).\n\n"
        f"{summary}",
        image,
    )
