import logging
from typing import Literal

from fastmcp import FastMCP
from fastmcp.utilities.types import Image

from browsercontrol.browser import browser
from browsercontrol.elements import ACTION_TIMEOUT_MS, ElementError
from browsercontrol.firefox.attachment import ActResult, ElementDisabledError, FirefoxAttachment
from browsercontrol.firefox.messages import KEY_NOT_EMULATED, NO_REACTION
from browsercontrol.pointer import track_pointer
from browsercontrol.tools._actions import (
    click_point,
    drag_ends,
    enter_text,
    explain,
    image_scale,
    not_a_text_field,
    one_end,
)
from browsercontrol.tools._dates import picker_value
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import (
    disabled_result,
    element_error_result,
    get_screenshot_with_summary,
)

logger = logging.getLogger(__name__)


def _reaction_note(result: ActResult) -> str:
    """In Firefox, say so when a simulated action left the page unchanged."""
    return f"\n\n{NO_REACTION}" if result.mutations == 0 and not result.url_changed else ""


def register_interaction_tools(mcp: FastMCP) -> None:
    """Register interaction tools with the MCP server."""

    async def _ff_click(
        firefox: FirefoxAttachment, element_id: int, button: str, count: int, verb: str
    ) -> tuple[str, Image]:
        try:
            try:
                ref = await browser.resolve_ref(element_id)
                elem = browser.get_element_map().get(element_id, {})
                text = (elem.get("text") or "no text")[:30]
                logger.info(f"Clicking element {element_id} in Firefox: {elem.get('tag')}")
                result = await firefox.click(ref, button, count)
            except ElementError as e:
                return await element_error_result(browser, e)
            except ElementDisabledError:
                return await disabled_result(browser, element_id, verb)
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            if button == "left" and count == 1:
                done = f"Clicked element {element_id} ({elem.get('tag', 'element')}: {text})"
            else:
                done = f"{verb.capitalize()} element {element_id}"
            return f"{done}\n\n{summary}{_reaction_note(result)}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Click failed: {e}")
            image, summary = await get_screenshot_with_summary(browser)
            return f"Error clicking element {element_id}: {e}\n\n{summary}", image

    async def _ff_click_at(
        firefox: FirefoxAttachment, x: int, y: int, button: str, count: int
    ) -> tuple[str, Image]:
        try:
            logger.info(f"Clicking at ({x}, {y}) in Firefox")
            scale = image_scale(browser)
            result = await firefox.click_at(x / scale, y / scale, button, count)
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            return f"Clicked at ({x}, {y})\n\n{summary}{_reaction_note(result)}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Click at coordinates failed: {e}")
            raise RuntimeError(f"Click at ({x}, {y}) failed: {e}") from None

    async def _ff_type_text(
        firefox: FirefoxAttachment, element_id: int, text: str
    ) -> tuple[str, Image]:
        try:
            try:
                ref = await browser.resolve_ref(element_id)
                logger.info(f"Typing into element {element_id}")
                elem = browser.get_element_map().get(element_id, {})
                text = picker_value(str(elem.get("type", "")), text)
                kind = (await firefox.fill(ref, text)).kind
            except ElementError as e:
                return await element_error_result(browser, e)
            except ElementDisabledError:
                return await disabled_result(browser, element_id, "typed into")
            if kind == "none":
                raise not_a_text_field(element_id, elem)
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            return f"Typed '{text}' into element {element_id}\n\n{summary}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Type text failed: {e}")
            raise RuntimeError(f"Type text failed: {e}") from None

    async def _ff_press_key(firefox: FirefoxAttachment, key: str) -> tuple[str, Image]:
        try:
            logger.info(f"Pressing key in Firefox: {key}")
            emulated = await firefox.press(key)
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            note = "" if emulated else f"\n\n{KEY_NOT_EMULATED.format(key=key)}"
            return f"Pressed key '{key}'\n\n{summary}{note}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Press key failed: {e}")
            raise RuntimeError(f"Press key '{key}' failed: {e}") from None

    async def _click(element_id: int) -> tuple[str, Image]:
        try:
            await browser.ensure_started()
            try:
                locator = await browser.resolve_element(element_id)
            except ElementError as e:
                return await element_error_result(browser, e)

            if await locator.is_disabled():
                return await disabled_result(browser, element_id, "clicked")

            elem = browser.get_element_map()[element_id]
            text = (elem.get("text") or "no text")[:30]
            logger.info(f"Clicking element {element_id}: {elem['tag']} - {text}")
            target = await browser.codegen_target(locator)
            async with track_pointer(browser.page):
                await locator.click(timeout=ACTION_TIMEOUT_MS)
            browser.log_action("click", target)
            await browser.settle()

            image, summary = await get_screenshot_with_summary(browser)
            return (
                f"Clicked element {element_id} ({elem['tag']}: {text})\n\n{summary}",
                image,
            )

        except Exception as e:
            logger.error(f"Click failed: {e}")
            try:
                image, summary = await get_screenshot_with_summary(browser)
                return f"Error clicking element {element_id}: {explain(e)}\n\n{summary}", image
            except Exception:
                raise RuntimeError(f"Click failed: {explain(e)}") from None

    async def _click_at(x: int, y: int, button: str, click_count: int) -> tuple[str, Image]:
        try:
            await browser.ensure_started()
            logger.info(f"Clicking at ({x}, {y})")
            hit = await click_point(browser, x, y, button, click_count)
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            return f"Clicked at ({x}, {y}){hit}\n\n{summary}", image
        except Exception as e:
            logger.error(f"Click at coordinates failed: {e}")
            raise RuntimeError(f"Click at ({x}, {y}) failed: {e}")

    @mcp.tool()
    async def type_text(element_id: int, text: str) -> str | tuple[str, Image]:
        """
        Type into a text field, replacing what it holds.

        Date and time fields take 2015-04-21 and 22:19, or common forms such as "April 21, 2015".

        Args:
            element_id: Its number on the screenshot
            text: Text to type
        """
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_type_text(firefox, element_id, text))
        try:
            await browser.ensure_started()
            try:
                locator = await browser.resolve_element(element_id)
            except ElementError as e:
                return await element_error_result(browser, e)

            if await locator.is_disabled():
                return await disabled_result(browser, element_id, "typed into")

            logger.info(f"Typing into element {element_id}")
            target = await browser.codegen_target(locator)
            text = await enter_text(browser, locator, element_id, text)
            browser.log_action("fill", target, text=text)
            image, summary = await get_screenshot_with_summary(browser)
            return f"Typed '{text}' into element {element_id}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Type text failed: {e}")
            raise RuntimeError(f"Type text failed: {explain(e)}") from None

    @mcp.tool()
    async def press_key(key: str) -> str | tuple[str, Image]:
        """
        Press a key or key combination on the focused element.

        Args:
            key: e.g. "Enter", "ArrowDown", "Shift+Tab", or "ControlOrMeta+C" for copy on any OS
        """
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_press_key(firefox, key))
        try:
            await browser.ensure_started()
            logger.info(f"Pressing key: {key}")
            await browser.page.keyboard.press(key)
            await browser.settle()
            browser.log_action("press", key=key)
            image, summary = await get_screenshot_with_summary(browser)
            return f"Pressed key '{key}'\n\n{summary}", image
        except Exception as e:
            logger.error(f"Press key failed: {e}")
            raise RuntimeError(f"Press key '{key}' failed: {e}")

    @mcp.tool()
    async def hover(element_id: int) -> tuple[str, Image]:
        """
        Hover over an element.

        Args:
            element_id: Its number on the screenshot
        """
        try:
            await browser.ensure_started()
            try:
                locator = await browser.resolve_element(element_id)
            except ElementError as e:
                return await element_error_result(browser, e)

            logger.info(f"Hovering over element {element_id}")
            target = await browser.codegen_target(locator)
            async with track_pointer(browser.page):
                await locator.hover(timeout=ACTION_TIMEOUT_MS)
            browser.log_action("hover", target)
            await browser.page.wait_for_timeout(300)

            image, summary = await get_screenshot_with_summary(browser)
            return f"Hovering over element {element_id}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Hover failed: {e}")
            raise RuntimeError(f"Hover failed: {explain(e)}") from None

    async def _click_variant(
        element_id: int, verb: str, button: str, click_count: int
    ) -> tuple[str, Image]:
        await browser.ensure_started()
        try:
            locator = await browser.resolve_element(element_id)
        except ElementError as e:
            return await element_error_result(browser, e)
        if await locator.is_disabled():
            return await disabled_result(browser, element_id, verb)

        logger.info(f"{verb.capitalize()} element {element_id}")
        target = await browser.codegen_target(locator)
        async with track_pointer(browser.page):
            await locator.click(
                button=button,  # type: ignore[arg-type]
                click_count=click_count,
                timeout=ACTION_TIMEOUT_MS,
            )
        browser.log_action("click", target, button=button, click_count=click_count)
        await browser.settle()
        image, summary = await get_screenshot_with_summary(browser)
        return f"{verb.capitalize()} element {element_id}\n\n{summary}", image

    @mcp.tool()
    async def drag(
        source_id: int | None = None,
        target_id: int | None = None,
        x: int | None = None,
        y: int | None = None,
        to_x: int | None = None,
        to_y: int | None = None,
    ) -> tuple[str, Image]:
        """
        Drag something and drop it elsewhere: lists, sliders, canvas.

        Give each end as an element number or, if it has none, a position on the latest screenshot.

        Args:
            source_id: Element to drag
            target_id: Element to drop onto
            x: Start, instead of source_id
            y: Start, with x
            to_x: Drop, instead of target_id
            to_y: Drop, with to_x
        """
        start = one_end("source_id", source_id, "x", x, "y", y)
        drop = one_end("target_id", target_id, "to_x", to_x, "to_y", to_y)
        try:
            await browser.ensure_started()
            logger.info(f"Dragging {start} onto {drop}")
            try:
                await drag_ends(browser, start, drop)
            except ElementError as e:
                return await element_error_result(browser, e)
            await browser.settle()

            image, summary = await get_screenshot_with_summary(browser)
            names = [
                f"element {end}" if isinstance(end, int) else str(end) for end in (start, drop)
            ]
            return f"Dragged {names[0]} onto {names[1]}\n\n{summary}", image
        except Exception as e:
            logger.error(f"Drag failed: {e}")
            raise RuntimeError(f"Drag failed: {explain(e)}") from None

    @mcp.tool()
    async def click(
        element_id: int | None = None,
        button: Literal["left", "right", "middle"] = "left",
        count: Literal[1, 2, 3] = 1,
        x: int | None = None,
        y: int | None = None,
    ) -> str | tuple[str, Image]:
        """
        Click an element by its number on the screenshot.

        For something without a number (canvas, maps), pass x and y instead: pixels on the latest
        viewport screenshot, not a full-page one. The result names what was hit.

        Args:
            element_id: Its number on the screenshot
            button: Right opens a context menu
            count: 2 for a double-click
            x: Instead of element_id
            y: With x
        """
        if element_id is None:
            if x is None or y is None:
                raise ValueError("click needs either element_id, or both x and y")
            if (firefox := browser.firefox) is not None:
                return await firefox_call(browser, _ff_click_at(firefox, x, y, button, count))
            return await _click_at(x, y, button, count)
        if x is not None or y is not None:
            raise ValueError("click needs either element_id, or both x and y")
        verb = {
            (1, "left"): "clicked",
            (1, "right"): "right-clicked",
            (1, "middle"): "middle-clicked",
            (2, "left"): "double-clicked",
        }.get((count, button), f"{button}-clicked x{count}")
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_click(firefox, element_id, button, count, verb))
        if button == "left" and count == 1:
            return await _click(element_id)
        try:
            return await _click_variant(element_id, verb, button, count)
        except Exception as e:
            logger.error(f"Click failed: {e}")
            raise RuntimeError(f"Click failed: {explain(e)}") from None

    logger.debug("Registered interaction tools")
