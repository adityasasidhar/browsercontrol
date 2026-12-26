"""act(): run several steps in one call and return a single screenshot."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from fastmcp import FastMCP
from fastmcp.utilities.types import Image

from browsercontrol.browser import browser
from browsercontrol.elements import ACTION_TIMEOUT_MS
from browsercontrol.firefox.attachment import (
    ElementDisabledError,
    FirefoxAttachment,
    NoSharedTabError,
)
from browsercontrol.firefox.messages import (
    BATCH_TAB_CHANGED,
    KEY_NOT_EMULATED,
    NO_REACTION,
    STEP_UNAVAILABLE,
)
from browsercontrol.navigation_policy import check_navigation_allowed
from browsercontrol.pointer import track_pointer
from browsercontrol.scrolling import describe_scroll, scroll_page
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import get_screenshot_with_summary
from browsercontrol.tools.interaction import enter_text, shown_text

logger = logging.getLogger(__name__)

MAX_STEPS = 25
SCROLL_AMOUNTS = {"small": 100, "medium": 400, "large": 800, "page": 720}

STEP_ACTIONS = (
    "click",
    "double_click",
    "right_click",
    "hover",
    "type",
    "press",
    "select",
    "check",
    "drag",
    "scroll",
    "navigate",
    "wait",
    "wait_for",
)
# Firefox has no hover or drag: the extension can only send simulated input.
FIREFOX_STEP_ACTIONS = tuple(a for a in STEP_ACTIONS if a not in ("hover", "drag"))


class TabChangedError(RuntimeError):
    """The Firefox tab an act call started in is no longer the agent's active tab."""

    def __init__(self) -> None:
        super().__init__(BATCH_TAB_CHANGED)


def _need(step: dict[str, Any], key: str) -> Any:
    if step.get(key) is None:
        raise ValueError(f"'{step.get('action')}' needs '{key}'")
    return step[key]


def _ms(step: dict[str, Any], key: str, default: float) -> int:
    return int(float(step.get(key, default)) * 1000)


def _scroll_delta(step: dict[str, Any]) -> tuple[str, int, int, int]:
    """A scroll step's direction, distance in pixels, and (dx, dy)."""
    direction = step.get("direction", "down")
    amount = step.get("amount", "medium")
    pixels = SCROLL_AMOUNTS.get(str(amount)) or int(amount)
    dx = {"left": -pixels, "right": pixels}.get(direction, 0)
    dy = {"up": -pixels, "down": pixels}.get(direction, 0)
    return direction, pixels, dx, dy


def _check_steps(steps: list[dict[str, Any]]) -> None:
    if not steps:
        raise ValueError("steps is empty")
    if len(steps) > MAX_STEPS:
        raise ValueError(f"at most {MAX_STEPS} steps per call")


async def _run_steps(
    steps: list[dict[str, Any]],
    stop_on_error: bool,
    run: Callable[[dict[str, Any]], Awaitable[str]],
    fatal: tuple[type[Exception], ...] = (),
) -> str:
    """Run the steps in order; the report, one line per step. A ``fatal`` error ends the run."""
    lines: list[str] = []
    failed = ran = 0
    for index, step in enumerate(steps, start=1):
        ran = index
        try:
            result = await run(step)
            lines.append(f"  {index}. ok: {result}")
        except Exception as e:
            failed += 1
            lines.append(f"  {index}. FAILED ({step.get('action')}): {e}")
            if stop_on_error or isinstance(e, fatal):
                skipped = len(steps) - index
                if skipped:
                    lines.append(f"  ... {skipped} remaining step(s) skipped")
                break
    return f"Ran {ran} of {len(steps)} step(s), {failed} failed:\n" + "\n".join(lines)


async def _run_step(step: dict[str, Any]) -> str:
    """Execute one step against the current page. Raises on failure."""
    action = step.get("action")
    page = browser.page

    if action == "navigate":
        url = _need(step, "url")
        check_navigation_allowed(url)
        await page.goto(url, wait_until="domcontentloaded")
        await browser.settle()
        browser.log_action("navigate", url=url)
        return f"navigated to {url}"
    if action == "press":
        key = _need(step, "key")
        await page.keyboard.press(key)
        await browser.settle(1500)
        browser.log_action("press", key=key)
        return f"pressed {key}"
    if action == "wait":
        ms = _ms(step, "seconds", 1)
        await page.wait_for_timeout(ms)
        browser.log_action("wait", ms=ms)
        return f"waited {ms}ms"
    if action == "wait_for":
        timeout = _ms(step, "timeout_seconds", 10)
        if step.get("text"):
            await page.get_by_text(step["text"]).first.wait_for(timeout=timeout)
            browser.log_action("wait_for_text", text=step["text"])
            return f"saw text {step['text']!r}"
        selector = _need(step, "selector")
        await page.locator(selector).first.wait_for(timeout=timeout)
        return f"saw selector {selector!r}"
    if action == "scroll":
        direction, pixels, dx, dy = _scroll_delta(step)
        moved = await scroll_page(page, dx, dy)
        browser.log_action("scroll", dx=dx, dy=dy, over=moved.over)
        return describe_scroll(direction, pixels, moved)

    element_id = int(_need(step, "element_id"))
    locator = await browser.resolve_element(element_id)
    target = await browser.codegen_target(locator)

    if action in ("click", "double_click", "right_click"):
        if await locator.is_disabled():
            raise ValueError(f"element {element_id} is disabled")
        button = "right" if action == "right_click" else "left"
        count = 2 if action == "double_click" else 1
        async with track_pointer(page):
            await locator.click(
                button=button,  # type: ignore[arg-type]
                click_count=count,
                timeout=ACTION_TIMEOUT_MS,
            )
        browser.log_action("click", target, button=button, click_count=count)
        await browser.settle(1500)
        return f"{action.replace('_', '-')}ed [{element_id}]"
    if action == "hover":
        async with track_pointer(page):
            await locator.hover(timeout=ACTION_TIMEOUT_MS)
        browser.log_action("hover", target)
        return f"hovered [{element_id}]"
    if action == "type":
        text = str(_need(step, "text"))
        elem = browser.get_element_map().get(element_id, {})
        secret = bool(target and target.get("password")) or elem.get("type") == "password"
        if not await enter_text(page, locator, element_id, text, secret=secret):
            raise ValueError(f"element {element_id} is not a text field")
        browser.log_action("fill", target, text=text)
        return f"typed {shown_text(text, secret)} into [{element_id}]"
    if action == "select":
        option = str(_need(step, "option"))
        await locator.select_option(option, timeout=ACTION_TIMEOUT_MS)
        browser.log_action("select", target, option=option)
        return f"selected {option!r} in [{element_id}]"
    if action == "check":
        checked = bool(step.get("checked", True))
        async with track_pointer(page):
            await locator.set_checked(checked, timeout=ACTION_TIMEOUT_MS)
        browser.log_action("check", target, checked=checked)
        return f"{'checked' if checked else 'unchecked'} [{element_id}]"
    if action == "drag":
        target_id = int(_need(step, "target_id"))
        dest = await browser.resolve_element(target_id)
        dest_desc = await browser.codegen_target(dest)
        async with track_pointer(page):
            await locator.drag_to(dest, timeout=ACTION_TIMEOUT_MS)
        browser.log_action("drag", target, dest=dest_desc)
        await browser.settle(1500)
        return f"dragged [{element_id}] onto [{target_id}]"
    raise ValueError(f"unknown action {action!r}; use one of: {', '.join(STEP_ACTIONS)}")


def _ff_check_tab(firefox: FirefoxAttachment, start_tab: int) -> None:
    """Apply the extension's tab events; stop if the batch's tab is no longer the active one."""
    browser.sync_firefox(firefox)
    if firefox.active_tab().tab_id != start_tab:
        raise TabChangedError()


async def _ff_run_step(
    firefox: FirefoxAttachment, step: dict[str, Any], notes: list[str], start_tab: int
) -> str:
    """Execute one step in the batch's Firefox tab. Raises on failure; ``notes`` gathers caveats.

    The batch stays in the tab it started in: if the user stops sharing it, or shares
    another tab, the step fails with ``TabChangedError`` rather than act elsewhere.
    """
    _ff_check_tab(firefox, start_tab)
    action = step.get("action")
    if action in ("hover", "drag"):
        available = ", ".join(FIREFOX_STEP_ACTIONS)
        raise ValueError(STEP_UNAVAILABLE.format(action=action, available=available))
    if action not in FIREFOX_STEP_ACTIONS:
        raise ValueError(
            f"unknown action {action!r}; use one of: {', '.join(FIREFOX_STEP_ACTIONS)}"
        )

    if action == "navigate":
        url = _need(step, "url")
        check_navigation_allowed(url)
        await firefox.goto(url)
        await browser.settle()
        return f"navigated to {url}"
    if action == "press":
        key = str(_need(step, "key"))
        if not await firefox.press(key):
            notes.append(KEY_NOT_EMULATED.format(key=key))
        await browser.settle(1500)
        return f"pressed {key}"
    if action == "wait":
        ms = _ms(step, "seconds", 1)
        await asyncio.sleep(ms / 1000)
        return f"waited {ms}ms"
    if action == "wait_for":
        timeout = _ms(step, "timeout_seconds", 10)
        text = step.get("text") or None
        selector = None if text else str(_need(step, "selector"))
        what = f"text {text!r}" if text else f"selector {selector!r}"
        if await firefox.wait_for(text=text, selector=selector, timeout_ms=timeout):
            raise TimeoutError(f"timed out after {timeout}ms waiting for {what}")
        return f"saw {what}"
    if action == "scroll":
        direction, pixels, dx, dy = _scroll_delta(step)
        await firefox.scroll(dx, dy)
        return f"scrolled {direction} {pixels}px"

    element_id = int(_need(step, "element_id"))
    ref = await browser.resolve_ref(element_id)
    if ref.tab_id != start_tab:  # Resolving applied tab events that moved the agent's tab.
        raise TabChangedError()
    try:
        if action == "type":
            text = str(_need(step, "text"))
            filled = await firefox.fill(ref, text)
            if filled.kind == "none":
                raise ValueError(f"element {element_id} is not a text field")
            elem = browser.get_element_map().get(element_id, {})
            secret = filled.password or elem.get("type") == "password"
            shown = "*" * len(text) if secret else repr(text)
            return f"typed {shown} into [{element_id}]"
        if action == "select":
            option = str(_need(step, "option"))
            await firefox.select(ref, option)
            return f"selected {option!r} in [{element_id}]"
        if action == "check":
            checked = bool(step.get("checked", True))
            await firefox.check(ref, checked)
            return f"{'checked' if checked else 'unchecked'} [{element_id}]"
        button = "right" if action == "right_click" else "left"
        count = 2 if action == "double_click" else 1
        result = await firefox.click(ref, button, count)
    except ElementDisabledError:
        raise ValueError(f"element {element_id} is disabled") from None
    if result.mutations == 0 and not result.url_changed:
        notes.append(NO_REACTION)
    await browser.settle(1500)
    return f"{action.replace('_', '-')}ed [{element_id}]"


def register_batch_tools(mcp: FastMCP) -> None:
    """Register the act batching tool with the MCP server."""

    async def _ff_act(
        firefox: FirefoxAttachment, steps: list[dict[str, Any]], stop_on_error: bool
    ) -> str | tuple[str, Image]:
        try:
            _check_steps(steps)
            # No shared tab: firefox_call answers with the waiting message.
            start_tab = firefox.active_tab().tab_id
            notes: list[str] = []
            report = await _run_steps(
                steps,
                stop_on_error,
                lambda step: _ff_run_step(firefox, step, notes, start_tab),
                fatal=(NoSharedTabError, TabChangedError),
            )
            caveats = "".join(f"\n\n{note}" for note in dict.fromkeys(notes))
            try:
                image, summary = await get_screenshot_with_summary(browser)
            except FIREFOX_NOTICES as e:
                # The tab left, or moved to a page Firefox keeps out: the report still counts.
                return f"{report}\n\n{e}{caveats}"
            except Exception as e:
                # The steps ran; losing the screenshot must not lose which of them did.
                logger.error(f"act screenshot failed: {e}")
                return f"{report}\n\nThe screenshot after the steps failed: {e}{caveats}"
            return f"{report}\n\n{summary}{caveats}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"act failed: {e}")
            raise RuntimeError(f"act failed: {e}") from None

    @mcp.tool()
    async def act(
        steps: list[dict[str, Any]], stop_on_error: bool = True
    ) -> str | tuple[str, Image]:
        """
        Run several steps in one call and return one screenshot at the end.

        Element IDs are stable, so they stay valid while earlier steps change the
        page, as long as the element is still on it. A step whose element is gone
        (e.g. after a navigation) fails as stale, so batch steps on the current page
        and navigate last.

        Each step is an object with "action" plus its fields:
          {"action": "click"|"double_click"|"right_click"|"hover", "element_id": 3}
          {"action": "type", "element_id": 4, "text": "hello"}
          {"action": "select", "element_id": 5, "option": "Canada"}
          {"action": "check", "element_id": 6, "checked": true}
          {"action": "drag", "element_id": 7, "target_id": 8}
          {"action": "press", "key": "Enter"}
          {"action": "scroll", "direction": "down", "amount": "medium"}
          {"action": "navigate", "url": "https://example.com"}
          {"action": "wait", "seconds": 1}
          {"action": "wait_for", "text": "Saved"}  (or "selector")

        Args:
            steps: The steps to run in order (at most 25)
            stop_on_error: Stop at the first failing step (default True)
        """
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_act(firefox, steps, stop_on_error))
        try:
            await browser.ensure_started()
            _check_steps(steps)
            report = await _run_steps(steps, stop_on_error, _run_step)
            image, summary = await get_screenshot_with_summary(browser)
            return f"{report}\n\n{summary}", image
        except Exception as e:
            logger.error(f"act failed: {e}")
            raise RuntimeError(f"act failed: {e}")

    logger.debug("Registered batch tools")
