import logging

from fastmcp import FastMCP
from fastmcp.utilities.types import Image

from browsercontrol.browser import browser
from browsercontrol.elements import ACTION_TIMEOUT_MS, ElementError
from browsercontrol.firefox.attachment import ElementDisabledError, FirefoxAttachment
from browsercontrol.tools._actions import explain, set_checkbox
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import (
    disabled_result,
    element_error_result,
    get_screenshot_with_summary,
)

logger = logging.getLogger(__name__)


def register_form_tools(mcp: FastMCP) -> None:
    """Register form tools with the MCP server."""

    async def _ff_select(
        firefox: FirefoxAttachment, element_id: int, option: str
    ) -> tuple[str, Image]:
        try:
            try:
                ref = await browser.resolve_ref(element_id)
                logger.info(f"Selecting option '{option}' from element {element_id}")
                label, value = await firefox.select(ref, option)
            except ElementError as e:
                return await element_error_result(browser, e)
            except ElementDisabledError:
                return await disabled_result(browser, element_id, "changed")
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            return (
                f"Selected {label!r} from element {element_id} "
                f"(value is now {value!r})\n\n{summary}",
                image,
            )
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Select option failed: {e}")
            raise RuntimeError(f"Select option failed: {e}") from None

    async def _ff_check(
        firefox: FirefoxAttachment, element_id: int, check: bool
    ) -> tuple[str, Image]:
        try:
            try:
                ref = await browser.resolve_ref(element_id)
                logger.info(f"{'Checking' if check else 'Unchecking'} element {element_id}")
                is_checked = await firefox.check(ref, check)
            except ElementError as e:
                return await element_error_result(browser, e)
            except ElementDisabledError:
                return await disabled_result(browser, element_id, "changed")
            await browser.settle()
            image, summary = await get_screenshot_with_summary(browser)
            action = "Checked" if check else "Unchecked"
            return (
                f"{action} element {element_id} (checked is now {is_checked})\n\n{summary}",
                image,
            )
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Check checkbox failed: {e}")
            raise RuntimeError(f"Check checkbox failed: {e}") from None

    @mcp.tool()
    async def select_option(element_id: int, option: str) -> str | tuple[str, Image]:
        """
        Select an option in a dropdown.

        Args:
            element_id: Its number on the screenshot
            option: Its value or visible text
        """
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_select(firefox, element_id, option))
        try:
            await browser.ensure_started()
            try:
                element = await browser.resolve_element(element_id)
            except ElementError as e:
                return await element_error_result(browser, e)

            if await element.is_disabled():
                return await disabled_result(browser, element_id, "changed")

            logger.info(f"Selecting option '{option}' from element {element_id}")

            tag = await element.evaluate("el => el.tagName.toLowerCase()")
            if tag != "select":
                raise ValueError(
                    f"Element {element_id} is a <{tag}>, not a <select>. "
                    "select_option only works on dropdowns."
                )

            # Match against the dropdown's own options rather than page-wide text,
            # so a miss can never click an unrelated element elsewhere on the page.
            options = await element.evaluate(
                "el => Array.from(el.options).map(o => ({value: o.value, label: o.label || o.text}))"
            )
            match = next(
                (o for o in options if option in (o["value"], o["label"])),
                None,
            )
            if match is None:
                available = ", ".join(f"{o['label']!r} (value={o['value']!r})" for o in options)
                raise ValueError(
                    f"Element {element_id} has no option matching {option!r}. "
                    f"Available options: {available or '(none)'}"
                )

            target = await browser.codegen_target(element)
            await element.select_option(value=match["value"], timeout=ACTION_TIMEOUT_MS)
            browser.log_action("select", target, option=match["value"])

            selected = await element.evaluate("el => el.value")
            image, summary = await get_screenshot_with_summary(browser)
            return (
                f"Selected {match['label']!r} from element {element_id} "
                f"(value is now {selected!r})\n\n{summary}",
                image,
            )

        except Exception as e:
            logger.error(f"Select option failed: {e}")
            raise RuntimeError(f"Select option failed: {explain(e)}") from None

    @mcp.tool()
    async def check_checkbox(element_id: int, check: bool = True) -> str | tuple[str, Image]:
        """
        Set a checkbox or radio button on or off (not a toggle).

        Args:
            element_id: Its number on the screenshot
            check: On or off
        """
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_check(firefox, element_id, check))
        try:
            await browser.ensure_started()
            try:
                element = await browser.resolve_element(element_id)
            except ElementError as e:
                return await element_error_result(browser, e)

            logger.info(f"{'Checking' if check else 'Unchecking'} element {element_id}")
            if await element.is_disabled(timeout=ACTION_TIMEOUT_MS):
                return await disabled_result(browser, element_id, "changed")
            target = await browser.codegen_target(element)
            await set_checkbox(browser, element, element_id, check)
            browser.log_action("check", target, checked=check)
            image, summary = await get_screenshot_with_summary(browser)
            action = "Checked" if check else "Unchecked"
            return (
                f"{action} element {element_id} (checked is now {check})\n\n{summary}",
                image,
            )

        except Exception as e:
            logger.error(f"Check checkbox failed: {e}")
            raise RuntimeError(f"Check checkbox failed: {explain(e)}") from None

    @mcp.tool()
    async def upload_file(element_id: int, file_path: str) -> tuple[str, Image]:
        """
        Upload a file to a file input.

        Args:
            element_id: Its number on the screenshot
            file_path: Absolute path
        """
        try:
            import pathlib

            path = pathlib.Path(file_path)
            if not path.exists():
                raise ValueError(f"File not found: {file_path}")

            await browser.ensure_started()
            try:
                element = await browser.resolve_element(element_id)
            except ElementError as e:
                return await element_error_result(browser, e)

            logger.info(f"Uploading file '{file_path}' to element {element_id}")

            target = await browser.codegen_target(element)
            await element.set_input_files(str(path), timeout=ACTION_TIMEOUT_MS)
            browser.log_action("upload", target, path=str(path))

            image, summary = await get_screenshot_with_summary(browser)
            return f"Uploaded '{path.name}' to element {element_id}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Upload file failed: {e}")
            raise RuntimeError(f"Upload file failed: {e}")

    logger.debug("Registered form tools")
