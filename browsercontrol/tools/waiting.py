"""Waiting for page conditions, answering JS dialogs, and listing downloads."""

import asyncio
import logging
from typing import Literal

from fastmcp import FastMCP
from fastmcp.utilities.types import Image
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from browsercontrol.browser import browser
from browsercontrol.firefox.attachment import FirefoxAttachment
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import get_screenshot_with_summary

logger = logging.getLogger(__name__)

WAIT_STATES = ("visible", "hidden", "attached", "detached")


def _check_wait_args(
    text: str | None, selector: str | None, state: str, network_idle: bool, seconds: float | None
) -> None:
    if seconds is not None:
        if text or selector or network_idle:
            raise ValueError("seconds is a plain pause; don't combine it with a condition")
    elif state not in WAIT_STATES:
        raise ValueError(f"state must be one of {', '.join(WAIT_STATES)}")


def _wait_status(waited: list[str], timed_out: list[str], timeout_seconds: float) -> str:
    if timed_out:
        return f"Timed out after {timeout_seconds}s waiting for {', '.join(timed_out)}"
    return f"Done waiting for {', '.join(waited)}"


def register_waiting_tools(mcp: FastMCP) -> None:
    """Register wait, dialog, and download tools with the MCP server."""

    async def _ff_wait_for(
        firefox: FirefoxAttachment,
        text: str | None,
        selector: str | None,
        state: str,
        network_idle: bool,
        timeout_seconds: float,
        seconds: float | None,
    ) -> tuple[str, Image]:
        try:
            _check_wait_args(text, selector, state, network_idle, seconds)
            if seconds is not None:
                await asyncio.sleep(seconds)
                image, summary = await get_screenshot_with_summary(browser)
                return f"Waited {seconds}s\n\n{summary}", image
            timeout_ms = int(timeout_seconds * 1000)
            labels = {
                "text": f"text {text!r}",
                "selector": f"selector {selector!r}",
                "network": "network idle",
            }
            waited = [
                f"{labels[k]} to be {state}"
                for k, v in (("text", text), ("selector", selector))
                if v
            ]
            if network_idle:
                waited.append(labels["network"])
            timed_out: list[str] = []
            if waited:
                # The extension polls the page itself: one request for the whole wait.
                pending = await firefox.wait_for(
                    text=text or None,
                    selector=selector or None,
                    state=state,
                    network_idle=network_idle,
                    timeout_ms=timeout_ms,
                )
                timed_out = [labels[p] for p in pending if p in labels]
            else:
                waited.append("the page to settle")
                if not await firefox.settle(timeout_ms):
                    timed_out.append("the page to settle")
            image, summary = await get_screenshot_with_summary(browser)
            return f"{_wait_status(waited, timed_out, timeout_seconds)}\n\n{summary}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Wait for failed: {e}")
            raise RuntimeError(f"Wait for failed: {e}") from None

    @mcp.tool()
    async def wait_for(
        text: str | None = None,
        selector: str | None = None,
        state: Literal["visible", "hidden", "attached", "detached"] = "visible",
        network_idle: bool = False,
        timeout_seconds: float = 10.0,
        seconds: float | None = None,
    ) -> str | tuple[str, Image]:
        """
        Wait until a condition holds, or for a fixed time.

        Give text, a CSS selector, and/or network_idle. With none, it waits for the
        page to settle (load, network quiet, DOM quiet). Returns the screenshot
        either way and says whether the wait timed out. Pass seconds only for a
        plain pause (animations); prefer a condition.

        Args:
            text: Wait for an element containing this text
            selector: Wait for an element matching this CSS selector
            state: "visible" (default), "hidden", "attached", or "detached"
            network_idle: Also wait until no request has been in flight for 500ms
            timeout_seconds: Give up after this long (default 10)
            seconds: Just pause this long, then return the screenshot (no condition)
        """
        if (firefox := browser.firefox) is not None:
            return await firefox_call(
                browser,
                _ff_wait_for(
                    firefox, text, selector, state, network_idle, timeout_seconds, seconds
                ),
            )
        try:
            await browser.ensure_started()
            _check_wait_args(text, selector, state, network_idle, seconds)
            if seconds is not None:
                ms = int(seconds * 1000)
                await browser.page.wait_for_timeout(ms)
                browser.log_action("wait", ms=ms)
                image, summary = await get_screenshot_with_summary(browser)
                return f"Waited {seconds}s\n\n{summary}", image
            timeout_ms = int(timeout_seconds * 1000)
            page = browser.page
            waited: list[str] = []
            timed_out: list[str] = []

            for label, locator in (
                (f"text {text!r}", page.get_by_text(text).first if text else None),
                (f"selector {selector!r}", page.locator(selector).first if selector else None),
            ):
                if locator is None:
                    continue
                waited.append(f"{label} to be {state}")
                try:
                    await locator.wait_for(state=state, timeout=timeout_ms)
                except PlaywrightTimeoutError:
                    timed_out.append(label)

            if network_idle:
                waited.append("network idle")
                if not await browser.wait_for_network_idle(timeout_ms):
                    timed_out.append("network idle")

            if not waited:
                waited.append("the page to settle")
                await browser.settle(timeout_ms)

            if text and state == "visible" and f"text {text!r}" not in timed_out:
                browser.log_action("wait_for_text", text=text)

            image, summary = await get_screenshot_with_summary(browser)
            return f"{_wait_status(waited, timed_out, timeout_seconds)}\n\n{summary}", image
        except Exception as e:
            logger.error(f"Wait for failed: {e}")
            raise RuntimeError(f"Wait for failed: {e}")

    @mcp.tool()
    async def handle_dialog(accept: bool = True, prompt_text: str | None = None) -> str:
        """
        Choose how to answer the next JS dialog (alert, confirm, prompt, beforeunload).

        Call it before the action that opens the dialog. Without it, confirms and
        prompts are dismissed and alerts acknowledged; either way the next
        screenshot's text reports the dialog and how it was answered.

        Args:
            accept: True to press OK, False to press Cancel
            prompt_text: Text to enter into a prompt() dialog (only used when accepting)
        """
        await browser.ensure_started()
        browser.session.dialog_policy = {"accept": accept, "prompt_text": prompt_text}
        browser.log_action("dialog", accept=accept, prompt_text=prompt_text)
        answer = "accept" if accept else "dismiss"
        if accept and prompt_text is not None:
            answer += f" with {prompt_text!r}"
        recent = browser.session.dialogs[-5:]
        lines = [f"The next JS dialog will be answered: {answer}."]
        if recent:
            lines.append("Recent dialogs:")
            lines += [f"  {d['type']}: {d['message'][:100]!r} -> {d['outcome']}" for d in recent]
        return "\n".join(lines)

    @mcp.tool()
    async def list_downloads() -> str:
        """List files downloaded in this session, with where they were saved."""
        await browser.ensure_started()
        downloads = browser.session.downloads
        if not downloads:
            return "No downloads yet. Clicking a download link saves the file automatically."
        lines = ["Downloads:"]
        lines += [f"  {d['filename']} -> {d['path']} (from {d['url'][:100]})" for d in downloads]
        return "\n".join(lines)

    logger.debug("Registered waiting tools")
