import logging
from typing import Any, Literal

from fastmcp import FastMCP
from fastmcp.utilities.types import Image

from browsercontrol.browser import browser
from browsercontrol.firefox.attachment import FirefoxAttachment
from browsercontrol.navigation_policy import check_navigation_allowed
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import get_screenshot_with_summary

logger = logging.getLogger(__name__)


def _format_tabs(tabs: list[dict[str, Any]]) -> str:
    """The tab list, the active tab starred."""
    lines = ["Open Tabs:"]
    for tab in tabs:
        active_marker = "*" if tab["active"] else " "
        lines.append(f"{active_marker} [{tab['index']}] {tab['title']} - {tab['url']}")
    return "\n".join(lines)


def register_tab_tools(mcp: FastMCP) -> None:
    """Register tab management tools with the MCP server."""

    async def _create_tab(url: str | None = None) -> tuple[str, Image]:
        try:
            if url:
                check_navigation_allowed(url)
            await browser.ensure_started()
            await browser.create_tab(url)
            browser.log_action("tab_new", url=url)

            image, summary = await get_screenshot_with_summary(browser)
            msg = "Created new tab" + (f" and navigated to {url}" if url else "")
            return f"{msg}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Create tab failed: {e}")
            raise RuntimeError(f"Create tab failed: {e}")

    async def _switch_tab(index: int) -> tuple[str, Image]:
        try:
            await browser.ensure_started()
            await browser.switch_to_tab(index)
            browser.log_action("tab_switch", index=index)

            image, summary = await get_screenshot_with_summary(browser)
            return f"Switched to tab {index}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Switch tab failed: {e}")
            raise RuntimeError(f"Switch tab failed: {e}")

    async def _close_tab(index: int) -> tuple[str, Image]:
        try:
            await browser.ensure_started()
            pages = browser.page.context.pages
            active = 0 <= index < len(pages) and pages[index] is browser.page
            await browser.close_tab(index)
            browser.log_action("tab_close", index=index, active=active)

            image, summary = await get_screenshot_with_summary(browser)
            return f"Closed tab {index}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Close tab failed: {e}")
            raise RuntimeError(f"Close tab failed: {e}")

    async def _ff_tabs(
        firefox: FirefoxAttachment, action: str, index: int | None, url: str | None
    ) -> str | tuple[str, Image]:
        try:
            if action == "list":
                return _format_tabs(await firefox.list_tabs())
            if action == "new":
                if url:
                    check_navigation_allowed(url)
                await firefox.new_tab(url)
                await browser.settle()
                msg = "Created new tab" + (f" and navigated to {url}" if url else "")
            elif action == "switch":
                await firefox.switch_tab(index or 0)
                msg = f"Switched to tab {index}"
            else:
                await firefox.close_tab(index or 0)
                msg = f"Closed tab {index}"
            image, summary = await get_screenshot_with_summary(browser)
            return f"{msg}\n\n{summary}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            verb = {"list": "List tabs", "new": "Create tab", "switch": "Switch tab"}
            logger.error(f"{verb.get(action, 'Close tab')} failed: {e}")
            raise RuntimeError(f"{verb.get(action, 'Close tab')} failed: {e}") from None

    async def _list_tabs() -> str:
        try:
            await browser.ensure_started()
            return _format_tabs(await browser.list_tabs())

        except Exception as e:
            logger.error(f"List tabs failed: {e}")
            raise RuntimeError(f"List tabs failed: {e}")

    @mcp.tool()
    async def tabs(
        action: Literal["list", "new", "switch", "close"] = "list",
        index: int | None = None,
        url: str | None = None,
    ) -> str | tuple[str, Image]:
        """
        List, open, switch, or close tabs.

        "list" returns the tabs as text (the active one starred). "new" opens a tab
        (at url, if given) and switches to it; "switch" and "close" take the 0-based
        index from the list. Every action but "list" returns the screenshot.

        Args:
            action: "list" (default), "new", "switch", or "close"
            index: The 0-based tab index, for "switch" and "close"
            url: URL to open, for "new"
        """
        if action in ("switch", "close") and index is None:
            raise ValueError(f"tabs(action={action!r}) needs index")
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_tabs(firefox, action, index, url))
        if action == "list":
            return await _list_tabs()
        if action == "new":
            return await _create_tab(url)
        if index is None:
            raise ValueError(f"tabs(action={action!r}) needs index")
        if action == "switch":
            return await _switch_tab(index)
        return await _close_tab(index)

    logger.debug("Registered tab tools")
