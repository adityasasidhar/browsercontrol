import logging
from typing import Literal

from fastmcp import FastMCP
from fastmcp.utilities.types import Image

from browsercontrol.browser import browser
from browsercontrol.navigation_policy import check_navigation_allowed
from browsercontrol.tools._summary import get_screenshot_with_summary

logger = logging.getLogger(__name__)


def register_tab_tools(mcp: FastMCP) -> None:
    """Register tab management tools with the MCP server."""

    async def _create_tab(url: str | None = None) -> tuple[str, Image]:
        try:
            if url:
                check_navigation_allowed(url)
            await browser.ensure_started()
            await browser.create_tab(url)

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

            image, summary = await get_screenshot_with_summary(browser)
            return f"Switched to tab {index}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Switch tab failed: {e}")
            raise RuntimeError(f"Switch tab failed: {e}")

    async def _close_tab(index: int) -> tuple[str, Image]:
        try:
            await browser.ensure_started()
            await browser.close_tab(index)

            image, summary = await get_screenshot_with_summary(browser)
            return f"Closed tab {index}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Close tab failed: {e}")
            raise RuntimeError(f"Close tab failed: {e}")

    async def _list_tabs() -> str:
        try:
            await browser.ensure_started()
            tabs = await browser.list_tabs()

            lines = ["Open Tabs:"]
            for tab in tabs:
                active_marker = "*" if tab["active"] else " "
                lines.append(f"{active_marker} [{tab['index']}] {tab['title']} - {tab['url']}")

            return "\n".join(lines)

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
