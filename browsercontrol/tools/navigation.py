import asyncio
import logging
from typing import Literal

from fastmcp import FastMCP
from fastmcp.utilities.types import Image

from browsercontrol.browser import browser
from browsercontrol.config import config
from browsercontrol.elements import ElementError
from browsercontrol.firefox.attachment import FirefoxAttachment
from browsercontrol.navigation_policy import NavigationBlockedError, check_navigation_allowed
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import element_error_result, get_screenshot_with_summary

logger = logging.getLogger(__name__)

HISTORY_ACTIONS = ("back", "forward", "reload")
HISTORY_DONE = {
    "back": "Navigated back",
    "forward": "Navigated forward",
    "reload": "Page refreshed",
}
HISTORY_FAILED = {"back": "going back", "forward": "going forward", "reload": "refreshing"}
SCROLL_AMOUNTS = {"small": 100, "medium": 400, "large": 800, "page": 720}


def _scroll_pixels(amount: str) -> int:
    """Pixels for a named or numeric scroll amount (400 when it is neither)."""
    pixels = SCROLL_AMOUNTS.get(amount)
    if pixels is None:
        try:
            pixels = int(amount)
        except ValueError:
            pixels = 400
    return pixels


def register_navigation_tools(mcp: FastMCP) -> None:
    """Register navigation tools with the MCP server."""

    async def _goto(url: str) -> tuple[str, Image]:
        try:
            check_navigation_allowed(url)
            await browser.ensure_started()
            logger.info(f"Navigating to: {url}")

            try:
                await browser.page.goto(
                    url, wait_until="domcontentloaded", timeout=config.timeout_ms
                )
            except Exception as e:
                # Handle localhost vs 127.0.0.1 resolution issues
                if "ERR_CONNECTION_REFUSED" in str(e) and "localhost" in url:
                    fallback_url = url.replace("localhost", "127.0.0.1")
                    check_navigation_allowed(fallback_url)  # the host changes: re-check it
                    logger.info(f"Navigation to localhost failed, retrying with: {fallback_url}")
                    await browser.page.goto(
                        fallback_url, wait_until="domcontentloaded", timeout=config.timeout_ms
                    )
                    url = fallback_url  # Update for success message
                else:
                    raise e

            await browser.settle()
            browser.log_action("navigate", url=url)
            image, summary = await get_screenshot_with_summary(browser)
            return f"Navigated to {url}\n\n{summary}", image
        except NavigationBlockedError as e:
            logger.warning(str(e))
            raise RuntimeError(str(e))
        except Exception as e:
            logger.error(f"Navigation failed: {e}")
            try:
                image, summary = await get_screenshot_with_summary(browser)
                return f"Error navigating to {url}: {e}\n\n{summary}", image
            except Exception:
                raise RuntimeError(f"Navigation failed: {e}")

    async def _ff_goto(firefox: FirefoxAttachment, url: str) -> tuple[str, Image]:
        try:
            check_navigation_allowed(url)
        except NavigationBlockedError as e:
            logger.warning(str(e))
            raise RuntimeError(str(e)) from None
        try:
            await firefox.goto(url)
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Navigation failed: {e}")
            image, summary = await get_screenshot_with_summary(browser)
            return f"Error navigating to {url}: {e}\n\n{summary}", image
        await browser.settle()
        image, summary = await get_screenshot_with_summary(browser)
        return f"Navigated to {url}\n\n{summary}", image

    async def _ff_history(firefox: FirefoxAttachment, kind: str) -> tuple[str, Image]:
        try:
            await firefox.history(kind)
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Navigate {kind} failed: {e}")
            image, summary = await get_screenshot_with_summary(browser)
            return f"Error {HISTORY_FAILED[kind]}: {e}\n\n{summary}", image
        await browser.settle()
        image, summary = await get_screenshot_with_summary(browser)
        return f"{HISTORY_DONE[kind]}\n\n{summary}", image

    async def _ff_scroll(
        firefox: FirefoxAttachment, direction: str, amount: str, element_id: int | None
    ) -> tuple[str, Image]:
        try:
            if element_id is not None:
                try:
                    await firefox.scroll_into_view(await browser.resolve_ref(element_id))
                except ElementError as e:
                    return await element_error_result(browser, e)
                await asyncio.sleep(0.3)
                image, summary = await get_screenshot_with_summary(browser)
                return f"Scrolled to element {element_id}\n\n{summary}", image
            if amount in ("top", "bottom"):
                await firefox.scroll_edge("top" if amount == "top" else "bottom")
                image, summary = await get_screenshot_with_summary(browser)
                return f"Scrolled to {amount}\n\n{summary}", image
            pixels = _scroll_pixels(amount)
            dx = {"left": -pixels, "right": pixels}.get(direction, 0)
            dy = {"up": -pixels, "down": pixels}.get(direction, 0)
            await firefox.scroll(dx, dy)
            image, summary = await get_screenshot_with_summary(browser)
            return f"Scrolled {direction} by {pixels}px\n\n{summary}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Scroll failed: {e}")
            raise RuntimeError(f"Scroll failed: {e}") from None

    async def _history(kind: str) -> tuple[str, Image]:
        done, failed = HISTORY_DONE, HISTORY_FAILED
        try:
            await browser.ensure_started()
            page = browser.page
            if kind == "back":
                await page.go_back(timeout=config.timeout_ms)
            elif kind == "forward":
                await page.go_forward(timeout=config.timeout_ms)
            else:
                await page.reload(timeout=config.timeout_ms)
            await browser.settle()
            browser.log_action(kind)
            image, summary = await get_screenshot_with_summary(browser)
            return f"{done[kind]}\n\n{summary}", image
        except Exception as e:
            logger.error(f"Navigate {kind} failed: {e}")
            image, summary = await get_screenshot_with_summary(browser)
            return f"Error {failed[kind]}: {e}\n\n{summary}", image

    @mcp.tool()
    async def navigate(url: str) -> str | tuple[str, Image]:
        """
        Open a URL, or move through history. Returns the annotated screenshot.

        Args:
            url: The URL to open, or "back", "forward", or "reload" to go back,
                go forward, or refresh the current page.
        """
        kind = url.strip().lower()
        if (firefox := browser.firefox) is not None:
            if kind in HISTORY_ACTIONS:
                return await firefox_call(browser, _ff_history(firefox, kind))
            return await firefox_call(browser, _ff_goto(firefox, url))
        if kind in HISTORY_ACTIONS:
            return await _history(kind)
        return await _goto(url)

    @mcp.tool()
    async def scroll(
        direction: Literal["up", "down", "left", "right"] = "down",
        amount: str = "medium",
        element_id: int | None = None,
    ) -> str | tuple[str, Image]:
        """
        Scroll the page, or bring one element into view.

        Args:
            direction: "up", "down", "left", or "right"
            amount: "small" (100px), "medium" (400px), "large" (800px),
                    "page" (full viewport), "top", "bottom", or pixels like "500"
            element_id: Scroll this element (number label) into the middle of the
                viewport instead; direction and amount are ignored
        """
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_scroll(firefox, direction, amount, element_id))
        try:
            await browser.ensure_started()

            if element_id is not None:
                try:
                    locator = await browser.resolve_element(element_id)
                except ElementError as e:
                    return await element_error_result(browser, e)
                await locator.evaluate(
                    "el => el.scrollIntoView({block: 'center', inline: 'nearest'})"
                )
                await browser.page.wait_for_timeout(300)
                image, summary = await get_screenshot_with_summary(browser)
                return f"Scrolled to element {element_id}\n\n{summary}", image

            if amount == "top":
                await browser.page.evaluate("window.scrollTo(0, 0)")
                browser.log_action("scroll", dx=0, dy=-1_000_000)
                image, summary = await get_screenshot_with_summary(browser)
                return f"Scrolled to top\n\n{summary}", image

            if amount == "bottom":
                await browser.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                browser.log_action("scroll", dx=0, dy=1_000_000)
                image, summary = await get_screenshot_with_summary(browser)
                return f"Scrolled to bottom\n\n{summary}", image

            pixels = _scroll_pixels(amount)

            if direction == "up":
                await browser.page.evaluate(f"window.scrollBy(0, -{pixels})")
            elif direction == "down":
                await browser.page.evaluate(f"window.scrollBy(0, {pixels})")
            elif direction == "left":
                await browser.page.evaluate(f"window.scrollBy(-{pixels}, 0)")
            elif direction == "right":
                await browser.page.evaluate(f"window.scrollBy({pixels}, 0)")

            dx = {"left": -pixels, "right": pixels}.get(direction, 0)
            dy = {"up": -pixels, "down": pixels}.get(direction, 0)
            browser.log_action("scroll", dx=dx, dy=dy)
            image, summary = await get_screenshot_with_summary(browser)
            return f"Scrolled {direction} by {pixels}px\n\n{summary}", image

        except Exception as e:
            logger.error(f"Scroll failed: {e}")
            raise RuntimeError(f"Scroll failed: {e}")

    logger.debug("Registered navigation tools")
