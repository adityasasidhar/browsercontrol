import json
import logging
import math
import re
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from fastmcp.utilities.types import Image
from playwright.async_api import Error as PlaywrightError

from browsercontrol.browser import browser
from browsercontrol.config import RESPONSE_MODES, config
from browsercontrol.elements import ElementError, strip_marks
from browsercontrol.firefox.attachment import FirefoxAttachment
from browsercontrol.firefox.messages import ARIA_UNAVAILABLE, FULL_PAGE_UNAVAILABLE
from browsercontrol.pointer import HIDE_POINTER_STYLE
from browsercontrol.session import _unique_path
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import get_screenshot_with_summary

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 10_000
MAX_TREE_CHARS = 20_000
MAX_MARKDOWN_CHARS = 30_000

# Form fields report their value; everything else its rendered text.
READ_TEXT_JS = """
(el) => {
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) return String(el.value ?? '');
    return (el.innerText || el.textContent || '').trim();
}
"""


def _pdf_file_name(file_name: str | None, title: str) -> str:
    """A bare ``.pdf`` file name: no directories, defaulting to the page title."""
    name = Path(file_name.replace("\\", "/")).name if file_name else ""
    if not name:
        name = re.sub(r"[^\w\- ]+", "", title).strip()[:80] or "page"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return name


def _js_number(value: float) -> str | float:
    """NaN and the infinities as JS spells them (JSON has no literal for them)."""
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    return value


def _json_safe(value: Any) -> Any:
    if isinstance(value, float):
        return _js_number(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


def _format_js_value(value: Any) -> str:
    """Show a JS result the way a console would: objects as JSON, null/undefined by name.

    Non-finite numbers inside objects become the strings "NaN", "Infinity", and
    "-Infinity", so the output stays valid JSON.
    """
    if value is None:
        return "undefined"
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(_json_safe(value), indent=2, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            return str(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(_js_number(value))
    return str(value)


def _markdown(html: str) -> str:
    """The page's HTML as markdown, without SoM tags, cut at MAX_MARKDOWN_CHARS."""
    from markdownify import markdownify

    # markdownify drops <script> and <style> on its own. Naming them in strip= would drop only the
    # tags and keep the code inside them as text.
    markdown = markdownify(strip_marks(html), heading_style="ATX")
    if len(markdown) > MAX_MARKDOWN_CHARS:
        markdown = markdown[:MAX_MARKDOWN_CHARS] + "\n\n... [content truncated]"
    return markdown


def _element_text(element_id: int, text: str) -> str:
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + "\n... [text truncated]"
    return f"Element {element_id} text: {text}"


def register_content_tools(mcp: FastMCP) -> None:
    """Register content extraction tools with the MCP server."""

    async def _get_page_content() -> tuple[str, Image]:
        """Get the page content as markdown text."""
        try:
            await browser.ensure_started()
            markdown = _markdown(await browser.page.content())
            image, summary = await get_screenshot_with_summary(browser)
            return f"{markdown}\n\n---\n{summary}", image

        except Exception as e:
            logger.error(f"Get page content failed: {e}")
            raise RuntimeError(f"Get page content failed: {e}")

    async def _get_text(element_id: int) -> str:
        """
        Get the full, current text of an element by its ID.

        Reads the live page, so it returns the whole text (not the truncated
        label from the summary). Form fields return their current value.

        Args:
            element_id: The number label of the element
        """
        try:
            await browser.ensure_started()
            try:
                locator = await browser.resolve_element(element_id)
            except ElementError as e:
                return f"Error: {e}"

            return _element_text(element_id, await locator.evaluate(READ_TEXT_JS))

        except Exception as e:
            logger.error(f"Get text failed: {e}")
            raise RuntimeError(f"Get text failed: {e}")

    async def _get_accessibility_tree(
        element_id: int | None = None, depth: int | None = None
    ) -> str:
        """
        Get the accessibility tree (ARIA snapshot) of the page or one element as text.

        Much cheaper than a screenshot: use it to read text-heavy pages or to find
        a page's structure (headings, landmarks, lists, links, form controls)
        before acting. Element IDs still come from the annotated screenshot.

        Args:
            element_id: Number label of an element to snapshot; omit for the whole page
            depth: Maximum nesting depth to include; omit for the full tree
        """
        try:
            await browser.ensure_started()
            if element_id is None:
                locator = browser.page.locator("body")
            else:
                try:
                    locator = await browser.resolve_element(element_id)
                except ElementError as e:
                    return f"Error: {e}"

            tree = await locator.aria_snapshot(depth=depth)
            if len(tree) > MAX_TREE_CHARS:
                tree = (
                    tree[:MAX_TREE_CHARS]
                    + f"\n... [tree truncated at {MAX_TREE_CHARS:,} characters; "
                    "pass depth or element_id to narrow it]"
                )
            scope = "page" if element_id is None else f"element {element_id}"
            return f"Accessibility tree of {scope}:\n{tree}"

        except Exception as e:
            logger.error(f"Get accessibility tree failed: {e}")
            raise RuntimeError(f"Get accessibility tree failed: {e}")

    async def _get_page_info() -> str:
        """Get current page URL and title."""
        try:
            await browser.ensure_started()
            url = browser.page.url
            title = await browser.page.title()

            return f"Title: {title}\nURL: {url}"

        except Exception as e:
            logger.error(f"Get page info failed: {e}")
            raise RuntimeError(f"Get page info failed: {e}")

    async def _ff_page_content(
        firefox: FirefoxAttachment, format: str, element_id: int | None
    ) -> str | tuple[str, Image]:
        try:
            if format == "text":
                if element_id is None:
                    return 'Error: get_page_content(format="text") needs element_id.'
                try:
                    ref = await browser.resolve_ref(element_id)
                    return _element_text(element_id, await firefox.read_text(ref))
                except ElementError as e:
                    return f"Error: {e}"
            if format == "aria":
                return ARIA_UNAVAILABLE
            html, title, url = await firefox.page_html()
            if format == "info":
                return f"Title: {title}\nURL: {url}"
            image, summary = await get_screenshot_with_summary(browser)
            return f"{_markdown(html)}\n\n---\n{summary}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Get page content failed: {e}")
            raise RuntimeError(f"Get page content failed: {e}") from None

    async def _ff_screenshot(annotate: bool, full_page: bool) -> str | tuple[str, Image]:
        if full_page:
            return FULL_PAGE_UNAVAILABLE
        try:
            if annotate:
                image, summary = await get_screenshot_with_summary(browser, force_image=True)
                return f"Screenshot captured (annotated)\n\n{summary}", image
            data = browser.encode_screenshot(await browser.tab.capture())
            return "Screenshot captured (clean)", Image(data=data, format=config.image_format)
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Screenshot failed: {e}")
            raise RuntimeError(f"Screenshot failed: {e}") from None

    @mcp.tool()
    async def get_page_content(
        format: Literal["markdown", "text", "aria", "info"] = "markdown",
        element_id: int | None = None,
        depth: int | None = None,
    ) -> str | tuple[str, Image]:
        """
        Read the page as text.

        - "markdown" (default): the whole page as markdown, plus the screenshot.
        - "text": the full, current text of element_id (form fields give their
          value), not the truncated label from the summary.
        - "aria": the accessibility tree (ARIA snapshot) of the page, or of
          element_id. Much cheaper than a screenshot: use it to read text-heavy
          pages or to learn their structure (headings, landmarks, lists, links,
          form controls) before acting.
        - "info": just the page title and URL.

        Args:
            format: "markdown" (default), "text", "aria", or "info"
            element_id: The element to read, for "text" (required) and "aria"
            depth: For "aria": maximum nesting depth to include; omit for the full tree
        """
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_page_content(firefox, format, element_id))
        if format == "text":
            if element_id is None:
                return 'Error: get_page_content(format="text") needs element_id.'
            return await _get_text(element_id)
        if format == "aria":
            return await _get_accessibility_tree(element_id, depth)
        if format == "info":
            return await _get_page_info()
        return await _get_page_content()

    @mcp.tool()
    async def run_javascript(script: str) -> tuple[str, Image]:
        """
        Run JavaScript in the page and return its result (objects as JSON).

        The script is an expression, such as "document.title", or a function, such
        as "() => { const n = 1; return n + 1; }", which is called. A bare statement
        like "return 1" is not valid on its own: wrap it in a function. A returned
        promise is awaited. A JavaScript error is reported as text, not raised. Use
        it to read state, inspect variables, or change the page.

        Args:
            script: JavaScript code to run, e.g. "document.title" or "() => window.myApp.state"
        """
        try:
            await browser.ensure_started()
            logger.info(f"Executing JavaScript: {script[:50]}...")
            try:
                value = await browser.page.evaluate(script)
                result = f"Result: {_format_js_value(value)}"
            except PlaywrightError as e:
                result = f"JavaScript error: {str(e).splitlines()[0]}"
            image, summary = await get_screenshot_with_summary(browser)
            return f"{result}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Run JavaScript failed: {e}")
            raise RuntimeError(f"Run JavaScript failed: {e}")

    @mcp.tool()
    async def screenshot(annotate: bool = True, full_page: bool = False) -> str | tuple[str, Image]:
        """
        Take a screenshot of the page.

        Args:
            annotate: If True, overlay numbered element markers (default). If False, clean screenshot.
            full_page: If True, capture the full scrollable page.
        """
        if browser.firefox is not None:
            return await firefox_call(browser, _ff_screenshot(annotate, full_page))
        try:
            await browser.ensure_started()

            if annotate and full_page:
                # Annotation not supported for full page, fallback to clean
                screenshot_bytes = await browser.page.screenshot(
                    type="png", full_page=True, scale="css", style=HIDE_POINTER_STYLE
                )
                data = browser.encode_screenshot(screenshot_bytes, track_scale=False)
                image = Image(data=data, format=config.image_format)
                return (
                    "Screenshot captured (clean) - Note: Annotation disabled for full-page screenshot.",
                    image,
                )

            elif annotate:
                image, summary = await get_screenshot_with_summary(browser, force_image=True)
                return f"Screenshot captured (annotated)\n\n{summary}", image
            else:
                screenshot_bytes = await browser.page.screenshot(
                    type="png", full_page=full_page, scale="css", style=HIDE_POINTER_STYLE
                )
                data = browser.encode_screenshot(screenshot_bytes, track_scale=not full_page)
                image = Image(data=data, format=config.image_format)
                return "Screenshot captured (clean)", image

        except Exception as e:
            logger.error(f"Screenshot failed: {e}")
            raise RuntimeError(f"Screenshot failed: {e}")

    @mcp.tool()
    async def set_response_mode(mode: str) -> str:
        """
        Choose how much each tool result shows, to save tokens. Applies to this session.

        Modes:
        - image: annotated screenshot plus element list (default).
        - text: element list and URL only, no image. Cheapest way to work on forms and
          text pages.
        - diff: a new screenshot only on a new page or when most elements changed;
          otherwise only the changes: new elements (+) and gone ones (-). The rest
          keep their IDs.
        - none: just an element count. Call screenshot() to look.

        screenshot() always returns an image, whatever the mode.

        Args:
            mode: One of "image", "text", "diff", "none", or "default" for the
                server's BROWSER_RESPONSE_MODE.
        """
        await browser.ensure_started()
        choice = mode.strip().lower()
        if choice == "default":
            browser.session.response_mode = None
            return f"Response mode reset to the server default ({config.response_mode})."
        if choice not in RESPONSE_MODES:
            return (
                f"Error: unknown mode {mode!r}. Use one of: {', '.join(RESPONSE_MODES)}, default."
            )
        browser.session.response_mode = choice
        return f"Response mode set to {choice}."

    @mcp.tool()
    async def save_pdf(
        file_name: str | None = None, landscape: bool = False, print_background: bool = True
    ) -> str:
        """
        Save the current page as a PDF in the downloads directory (needs headless Chromium).

        Args:
            file_name: File name for the PDF (directories are stripped). Defaults to the page title.
            landscape: Print in landscape orientation.
            print_background: Include background colors and images.
        """
        try:
            await browser.ensure_started()
            if browser.engine == "firefox":
                raise RuntimeError("PDF printing requires headless Chromium.")
            page = browser.page
            name = _pdf_file_name(file_name, await page.title())
            try:
                data = await page.pdf(landscape=landscape, print_background=print_background)
            except Exception as e:
                raise RuntimeError(
                    f"PDF printing failed ({e}). Chromium only prints PDFs in headless mode: "
                    "restart the server with BROWSER_HEADLESS=true."
                ) from e
            directory = config.downloads_dir
            directory.mkdir(parents=True, exist_ok=True)
            target = _unique_path(directory, name)
            target.write_bytes(data)
            return f"Saved PDF to {target} ({len(data):,} bytes)."

        except Exception as e:
            logger.error(f"Save PDF failed: {e}")
            raise RuntimeError(f"Save PDF failed: {e}")

    logger.debug("Registered content tools")
