import json
import logging
from typing import Any, Literal

from fastmcp import FastMCP
from fastmcp.utilities.types import Image
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page

from browsercontrol.browser import browser
from browsercontrol.elements import ACTION_TIMEOUT_MS, ElementError
from browsercontrol.firefox.attachment import ActResult, ElementDisabledError, FirefoxAttachment
from browsercontrol.firefox.messages import KEY_NOT_EMULATED, NO_REACTION
from browsercontrol.pointer import track_pointer
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import (
    disabled_result,
    element_error_result,
    get_screenshot_with_summary,
)

logger = logging.getLogger(__name__)

NON_TEXT_INPUT_TYPES = (
    "checkbox",
    "radio",
    "button",
    "submit",
    "reset",
    "file",
    "image",
    "range",
    "color",
    "hidden",
)

# How type_text should enter text: "fill" for native fields and contenteditable,
# "custom" for widgets that only declare a text role, "none" for everything else.
EDIT_KIND_JS = (
    """
el => {
    const NON_TEXT = """
    + json.dumps(NON_TEXT_INPUT_TYPES)
    + """;
    const tag = el.tagName;
    if (tag === 'TEXTAREA' || el.isContentEditable) return 'fill';
    if (tag === 'INPUT') {
        return NON_TEXT.includes((el.type || 'text').toLowerCase()) ? 'none' : 'fill';
    }
    const role = (el.getAttribute('role') || '').toLowerCase();
    return ['textbox', 'searchbox', 'combobox'].includes(role) ? 'custom' : 'none';
}
"""
)

# True when keyboard focus (in the element's own document, through shadow roots)
# sits in something that accepts typed text.
FOCUS_IS_EDITABLE_JS = """
el => {
    let a = el.ownerDocument.activeElement;
    while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
    return !!a && (a.isContentEditable || a.tagName === 'TEXTAREA' || a.tagName === 'INPUT');
}
"""


def _not_a_text_field(element_id: int, elem: dict[str, Any]) -> ValueError:
    return ValueError(
        f"Element {element_id} ({elem.get('tag', 'element')}"
        f"[{elem.get('type', '')}]) is not a text field. Use click, "
        "check_checkbox, select_option, or upload_file for it instead."
    )


def shown_text(text: str, secret: bool) -> str:
    """Typed text as a result may show it: a password only as stars."""
    return "*" * len(text) if secret else repr(text)


async def enter_text(
    page: Page, locator: Locator, element_id: int, text: str, *, secret: bool = False
) -> bool:
    """Replace what a text field or text widget holds. False if it isn't one.

    With ``secret``, an error never quotes the text: Playwright's own does, in its call log.
    """
    kind = await locator.evaluate(EDIT_KIND_JS)
    if kind == "none":
        return False
    try:
        if kind == "fill":
            await locator.fill(text, timeout=ACTION_TIMEOUT_MS)
            return True
        # A widget that only declares a text role: focus it by clicking,
        # then replace whatever it holds, as fill() would.
        async with track_pointer(page):
            await locator.click(timeout=ACTION_TIMEOUT_MS)
        if not await locator.evaluate(FOCUS_IS_EDITABLE_JS):
            raise ValueError(
                f"Clicking element {element_id} did not focus a text field, so nothing was typed."
            )
        await page.keyboard.press("ControlOrMeta+a")
        await page.keyboard.type(text)
        return True
    except PlaywrightError as e:
        if not secret:
            raise
        safe = [line for line in str(e).splitlines() if 'fill("' not in line]
        raise RuntimeError("\n".join(safe)) from None


def _reaction_note(result: ActResult) -> str:
    """In Firefox, say so when a simulated action left the page unchanged."""
    return f"\n\n{NO_REACTION}" if result.mutations == 0 and not result.url_changed else ""


def _image_scale(scale: Any) -> float:
    return float(scale) if isinstance(scale, (int, float)) and scale > 0 else 1.0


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
            scale = _image_scale(browser.image_scale)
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
                filled = await firefox.fill(ref, text)
            except ElementError as e:
                return await element_error_result(browser, e)
            except ElementDisabledError:
                return await disabled_result(browser, element_id, "typed into")
            elem = browser.get_element_map().get(element_id, {})
            if filled.kind == "none":
                raise _not_a_text_field(element_id, elem)
            shown = shown_text(text, filled.password or elem.get("type") == "password")
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            return f"Typed {shown} into element {element_id}\n\n{summary}", image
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
                return f"Error clicking element {element_id}: {e}\n\n{summary}", image
            except Exception:
                raise RuntimeError(f"Click failed: {e}")

    async def _click_at(x: int, y: int, button: str, click_count: int) -> tuple[str, Image]:
        try:
            await browser.ensure_started()
            logger.info(f"Clicking at ({x}, {y})")
            page = browser.page
            scale = _image_scale(browser.image_scale)
            page_x, page_y = x / scale, y / scale
            async with track_pointer(page):
                if button == "left" and click_count == 1:
                    await page.mouse.click(page_x, page_y)
                else:
                    await page.mouse.click(
                        page_x,
                        page_y,
                        button=button,  # type: ignore[arg-type]
                        click_count=click_count,
                    )
            browser.log_action(
                "click_at", x=page_x, y=page_y, button=button, click_count=click_count
            )
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            return f"Clicked at ({x}, {y})\n\n{summary}", image
        except Exception as e:
            logger.error(f"Click at coordinates failed: {e}")
            raise RuntimeError(f"Click at ({x}, {y}) failed: {e}")

    @mcp.tool()
    async def type_text(element_id: int, text: str) -> str | tuple[str, Image]:
        """
        Type text into a text field by its ID number, replacing what it holds.

        Works on text inputs, textareas, contenteditable regions, and widgets with
        role=textbox/searchbox/combobox. Checkboxes, buttons, dropdowns and file
        inputs are refused; use check_checkbox, click, select_option or upload_file.

        Args:
            element_id: The number label shown on the element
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
            elem = browser.get_element_map().get(element_id, {})
            secret = bool(target and target.get("password")) or elem.get("type") == "password"
            if not await enter_text(browser.page, locator, element_id, text, secret=secret):
                raise _not_a_text_field(element_id, elem)

            browser.log_action("fill", target, text=text)
            image, summary = await get_screenshot_with_summary(browser)
            return f"Typed {shown_text(text, secret)} into element {element_id}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Type text failed: {e}")
            raise RuntimeError(f"Type text failed: {e}")

    @mcp.tool()
    async def press_key(key: str) -> str | tuple[str, Image]:
        """
        Press a keyboard key or key combination on the focused element.

        Args:
            key: Key to press (e.g., "Enter", "Tab", "Escape", "ArrowDown", "Backspace"),
                 or a combination joined with "+" (e.g., "Control+A", "Shift+Tab",
                 "ControlOrMeta+C" for copy on any OS, "Control+Shift+T")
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
        Hover over an element by its ID number.

        Args:
            element_id: The number label shown on the element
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
            raise RuntimeError(f"Hover failed: {e}")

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
    async def drag(source_id: int, target_id: int) -> tuple[str, Image]:
        """
        Drag one element and drop it onto another (sortable lists, kanban cards, sliders).

        Both IDs come from the same, latest screenshot.

        Args:
            source_id: The number label of the element to drag
            target_id: The number label of the element to drop onto
        """
        try:
            await browser.ensure_started()
            try:
                source = await browser.resolve_element(source_id)
                dest = await browser.resolve_element(target_id)
            except ElementError as e:
                return await element_error_result(browser, e)

            logger.info(f"Dragging element {source_id} onto element {target_id}")
            source_desc = await browser.codegen_target(source)
            dest_desc = await browser.codegen_target(dest)
            async with track_pointer(browser.page):
                await source.drag_to(dest, timeout=ACTION_TIMEOUT_MS)
            browser.log_action("drag", source_desc, dest=dest_desc)
            await browser.settle()

            image, summary = await get_screenshot_with_summary(browser)
            return f"Dragged element {source_id} onto element {target_id}\n\n{summary}", image
        except Exception as e:
            logger.error(f"Drag failed: {e}")
            raise RuntimeError(f"Drag failed: {e}")

    @mcp.tool()
    async def click(
        element_id: int | None = None,
        button: Literal["left", "right", "middle"] = "left",
        count: Literal[1, 2, 3] = 1,
        x: int | None = None,
        y: int | None = None,
    ) -> str | tuple[str, Image]:
        """
        Click an element by the number shown in the screenshot, or click at x,y.

        Use button="right" for a context menu and count=2 to double-click. Pass x and y
        instead of element_id only when nothing usable is numbered (canvas, maps):
        they are measured on the latest viewport screenshot (not a full-page one),
        and mapped back to the page if screenshots are downscaled.

        Args:
            element_id: The number label shown on the element in the screenshot
            button: "left" (default), "right", or "middle"
            count: 1 for a click, 2 for a double-click, 3 for a triple-click
            x: X coordinate in screenshot pixels (with y, instead of element_id)
            y: Y coordinate in screenshot pixels (with x, instead of element_id)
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
            raise RuntimeError(f"Click failed: {e}")

    logger.debug("Registered interaction tools")
