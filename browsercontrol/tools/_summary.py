"""Annotated screenshot + element summary shared by every tool module."""

from contextvars import ContextVar
from typing import Any

from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.utilities.types import Image
from mcp.types import ImageContent

from browsercontrol.browser import BrowserManager
from browsercontrol.config import config
from browsercontrol.elements import ElementError
from browsercontrol.output import diff_elements

MAX_SUMMARY_ELEMENTS = 30
# Without an image the list is all the agent sees, so it may run longer.
MAX_TEXT_SUMMARY_ELEMENTS = 100
MAX_REMOVED_LINES = 10

# Set per tool call by ImageOmissionMiddleware. A tool result whose screenshot
# the response mode skipped sets it, and the middleware drops the empty image.
_omit_image: ContextVar[list[bool] | None] = ContextVar("bc_omit_image", default=None)


def format_element_summary(
    elem_map: dict[int, dict[str, Any]],
    limit: int = MAX_SUMMARY_ELEMENTS,
    added: set[int] | None = None,
) -> str:
    """Render the element map as one line per element, capped at ``limit``.

    IDs in ``added`` (new since the previous screenshot) are marked with ``+``.
    """
    summary_lines = [f"Found {len(elem_map)} interactive elements:"]
    for eid, elem in list(elem_map.items())[:limit]:
        tag = elem.get("tag", "unknown")
        elem_type = elem.get("type", "")
        # Show the input type so checkboxes, radios and file inputs are
        # distinguishable instead of all rendering as a bare "input".
        label = f"{tag}[{elem_type}]" if elem_type and elem_type != tag else tag
        # Collapse whitespace so multi-line text (e.g. a <select>'s options)
        # cannot break the one-line-per-element format.
        text = " ".join((elem.get("text") or "").split())[:40]
        if elem.get("disabled"):
            label += " (disabled)"
        marker = "+ " if added and eid in added else "  "
        summary_lines.append(
            f"{marker}[{eid}] {label} - {text}" if text else f"{marker}[{eid}] {label}"
        )

    if len(elem_map) > limit:
        summary_lines.append(f"  ... and {len(elem_map) - limit} more")

    return "\n".join(summary_lines)


def _text_summary(
    mode: str,
    url: Any,
    previous: dict[int, dict[str, Any]],
    elem_map: dict[int, dict[str, Any]],
) -> str:
    """The summary for a result that carries no image."""
    if mode == "none":
        return (
            f"Found {len(elem_map)} interactive elements. No screenshot or element list "
            "(response mode 'none'); call screenshot() to see them."
        )
    lines = [f"No screenshot (response mode '{mode}'); call screenshot() to look."]
    if isinstance(url, str) and url:
        lines.append(f"Page: {url}")
    added: set[int] = set()
    if mode == "diff":
        added, removed = diff_elements(previous, elem_map)
        if not added and not removed:
            lines.append("No elements appeared or disappeared since the last screenshot.")
        else:
            lines.append(
                f"{len(added)} new (marked +), {len(removed)} gone since the last screenshot."
            )
        for gone in removed[:MAX_REMOVED_LINES]:
            lines.append(f"  - gone: {gone}")
        if len(removed) > MAX_REMOVED_LINES:
            lines.append(f"  - ... and {len(removed) - MAX_REMOVED_LINES} more gone")
    lines.append(format_element_summary(elem_map, MAX_TEXT_SUMMARY_ELEMENTS, added))
    return "\n".join(lines)


async def get_screenshot_with_summary(
    manager: BrowserManager, force_image: bool = False
) -> tuple[Image, str]:
    """Take an annotated SoM screenshot and summarize its elements.

    The response mode (set_response_mode, else BROWSER_RESPONSE_MODE) decides whether
    the result carries the image; ``force_image`` always includes it. The manager is
    passed in (rather than imported here) so each tool module uses its own ``browser``
    reference, which is what tests patch.
    """
    previous = manager.get_element_map()
    previous = previous if isinstance(previous, dict) else {}
    screenshot_bytes, elem_map = await manager.screenshot_with_som(force_image=force_image)
    image = Image(data=screenshot_bytes, format=config.image_format)
    if screenshot_bytes:
        summary = format_element_summary(elem_map)
    else:
        mode = manager.response_mode
        summary = _text_summary(
            mode if isinstance(mode, str) else "text", manager.page.url, previous, elem_map
        )
        holder = _omit_image.get()
        if holder is not None:
            holder[0] = True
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
