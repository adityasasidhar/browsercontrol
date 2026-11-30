import logging
import re
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.utilities.types import Image

from browsercontrol.browser import browser
from browsercontrol.config import RESPONSE_MODES, config
from browsercontrol.elements import ElementError, strip_marks
from browsercontrol.pointer import HIDE_POINTER_STYLE
from browsercontrol.session import _unique_path
from browsercontrol.tools._summary import get_screenshot_with_summary

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 10_000
MAX_TREE_CHARS = 20_000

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


def register_content_tools(mcp: FastMCP) -> None:
    """Register content extraction tools with the MCP server."""

    @mcp.tool()
    async def get_page_content() -> tuple[str, Image]:
        """Get the page content as markdown text."""
        try:
            await browser.ensure_started()
            from markdownify import markdownify

            html = strip_marks(await browser.page.content())
            markdown = markdownify(html, heading_style="ATX", strip=["script", "style"])

            if len(markdown) > 30000:
                markdown = markdown[:30000] + "\n\n... [content truncated]"

            image, summary = await get_screenshot_with_summary(browser)
            return f"{markdown}\n\n---\n{summary}", image

        except Exception as e:
            logger.error(f"Get page content failed: {e}")
            raise RuntimeError(f"Get page content failed: {e}")

    @mcp.tool()
    async def get_text(element_id: int) -> str:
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

            text = await locator.evaluate(READ_TEXT_JS)
            if len(text) > MAX_TEXT_CHARS:
                text = text[:MAX_TEXT_CHARS] + "\n... [text truncated]"
            return f"Element {element_id} text: {text}"

        except Exception as e:
            logger.error(f"Get text failed: {e}")
            raise RuntimeError(f"Get text failed: {e}")

    @mcp.tool()
    async def get_accessibility_tree(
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

    @mcp.tool()
    async def get_page_info() -> str:
        """Get current page URL and title."""
        try:
            await browser.ensure_started()
            url = browser.page.url
            title = await browser.page.title()

            return f"Title: {title}\nURL: {url}"

        except Exception as e:
            logger.error(f"Get page info failed: {e}")
            raise RuntimeError(f"Get page info failed: {e}")

    @mcp.tool()
    async def run_javascript(script: str) -> tuple[str, Image]:
        """
        Execute JavaScript and return the result.

        Args:
            script: JavaScript code to execute
        """
        try:
            await browser.ensure_started()
            logger.info(f"Executing JavaScript: {script[:50]}...")
            result = await browser.page.evaluate(script)
            image, summary = await get_screenshot_with_summary(browser)
            return f"Result: {result}\n\n{summary}", image

        except Exception as e:
            logger.error(f"Run JavaScript failed: {e}")
            raise RuntimeError(f"Run JavaScript failed: {e}")

    @mcp.tool()
    async def screenshot(annotate: bool = True, full_page: bool = False) -> tuple[str, Image]:
        """
        Take a screenshot of the page.

        Args:
            annotate: If True, overlay numbered element markers (default). If False, clean screenshot.
            full_page: If True, capture the full scrollable page.
        """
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
