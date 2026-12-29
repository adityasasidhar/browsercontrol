"""Element and pointer actions shared by the interaction tools and act()."""

import json
import math
import re
from typing import Any

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator

from browsercontrol.browser import BrowserManager
from browsercontrol.elements import ACTION_TIMEOUT_MS, ElementError
from browsercontrol.pointer import track_pointer
from browsercontrol.tools._dates import PICKER_FORMATS, picker_value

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

# EDIT_KIND_JS, but "readonly" for a native field that refuses typing, and the input
# type for the date and time pickers.
FIELD_KIND_JS = f"""
el => {{
    const kind = ({EDIT_KIND_JS.strip()})(el);
    if (kind !== 'fill') return kind;
    if (el.readOnly) return 'readonly';
    return el.tagName === 'INPUT' && {json.dumps(list(PICKER_FORMATS))}.includes(el.type)
        ? el.type : kind;
}}
"""

# True when keyboard focus (in the element's own document, through shadow roots)
# sits in something that accepts typed text.
FOCUS_IS_EDITABLE_JS = """
el => {
    let a = el.ownerDocument.activeElement;
    while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
    return !!a && (a.isContentEditable || a.tagName === 'TEXTAREA' || a.tagName === 'INPUT');
}
"""

# A short name for whatever is at a page position, looking into shadow roots.
HIT_JS = """
([x, y]) => {
    let el = document.elementFromPoint(x, y);
    while (el && el.shadowRoot) {
        const inner = el.shadowRoot.elementFromPoint(x, y);
        if (!inner || inner === el) break;
        el = inner;
    }
    if (!el) return '';
    const text = (el.innerText || (el.type === 'password' ? '' : el.value)
        || (el.matches('text, text *') ? el.textContent : ''))
        .toString().replace(/\\s+/g, ' ').trim().substring(0, 40);
    return '<' + el.tagName.toLowerCase() + (el.id ? ' id="' + el.id + '"' : '') + '>'
        + (text ? ' ' + JSON.stringify(text) : '');
}
"""

_COVERED = re.compile(r"-\s*(<.+?)\s+(?:from (<.+?) subtree )?intercepts pointer events")


def image_scale(manager: BrowserManager) -> float:
    """Screenshot pixels per page pixel; 1.0 when no screenshot was scaled."""
    scale = manager.image_scale
    return float(scale) if isinstance(scale, (int, float)) and scale > 0 else 1.0


def explain(error: Exception) -> str:
    """An action's error without Playwright's call log, naming what covered the element."""
    message = str(error)
    if not isinstance(error, PlaywrightError):
        return message
    covered = _COVERED.search(message)
    if covered:
        cover = (covered.group(2) or covered.group(1))[:120]
        return (
            f"it is covered by {cover}, which would get the click instead. "
            "Close or move that first, or act on it."
        )
    return message.split("\nCall log:")[0].strip()


def not_a_text_field(element_id: int, elem: dict[str, Any]) -> ValueError:
    return ValueError(
        f"Element {element_id} ({elem.get('tag', 'element')}"
        f"[{elem.get('type', '')}]) is not a text field. Use click, "
        "check_checkbox, select_option, or upload_file for it instead."
    )


async def enter_text(manager: BrowserManager, locator: Locator, element_id: int, text: str) -> str:
    """Replace what a text field holds; the text entered, which for dates is the ISO form.

    Raises ValueError when the element takes no text or did not keep it.
    """
    kind = await locator.evaluate(FIELD_KIND_JS, timeout=ACTION_TIMEOUT_MS)
    if kind == "readonly":
        raise ValueError(
            f"Element {element_id} is read-only, so nothing was typed. It may be filled by "
            "clicking it (for example a date picker) or by another control."
        )
    if kind == "fill":
        await locator.fill(text, timeout=ACTION_TIMEOUT_MS)
    elif kind in PICKER_FORMATS:
        text = picker_value(kind, text)
        await locator.fill(text, timeout=ACTION_TIMEOUT_MS)
        if text and not await locator.input_value(timeout=ACTION_TIMEOUT_MS):
            raise ValueError(
                f"Element {element_id} did not accept {text!r} and is empty. "
                f"This {kind} field takes {PICKER_FORMATS[kind]}."
            )
    elif kind == "custom":
        # A widget that only declares a text role: focus it by clicking,
        # then replace whatever it holds, as fill() would.
        async with track_pointer(manager.page):
            await locator.click(timeout=ACTION_TIMEOUT_MS)
        if not await locator.evaluate(FOCUS_IS_EDITABLE_JS):
            raise ValueError(
                f"Clicking element {element_id} did not focus a text field, so nothing was typed."
            )
        await manager.page.keyboard.press("ControlOrMeta+a")
        await manager.page.keyboard.type(text)
    else:
        raise not_a_text_field(element_id, manager.get_element_map().get(element_id, {}))
    return text


async def click_point(
    manager: BrowserManager, x: float, y: float, button: str = "left", count: int = 1
) -> str:
    """Click a position on the latest screenshot; a note naming what was there."""
    page = manager.page
    scale = image_scale(manager)
    page_x, page_y = x / scale, y / scale
    try:
        hit = await page.evaluate(HIT_JS, [page_x, page_y])
    except PlaywrightError:
        hit = None
    async with track_pointer(page):
        if button == "left" and count == 1:
            await page.mouse.click(page_x, page_y)
        else:
            await page.mouse.click(
                page_x,
                page_y,
                button=button,  # type: ignore[arg-type]
                click_count=count,
            )
    manager.log_action("click_at", x=page_x, y=page_y, button=button, click_count=count)
    return f" on {hit}" if isinstance(hit, str) and hit else ""


def drag_steps(distance: float) -> int:
    """Mouse moves for a drag this long: about one every 5 pixels, within reason."""
    return min(100, max(12, math.ceil(distance / 5)))


async def drag_points(
    manager: BrowserManager,
    source: Locator | tuple[float, float],
    dest: Locator | tuple[float, float],
) -> None:
    """Drag with the mouse between two ends: an element's center, or a screenshot position."""
    scale = image_scale(manager)
    if not isinstance(source, tuple):
        await source.scroll_into_view_if_needed(timeout=ACTION_TIMEOUT_MS)
    ends: list[tuple[float, float]] = []
    for end in (source, dest):
        if isinstance(end, tuple):
            ends.append((end[0] / scale, end[1] / scale))
            continue
        box = await end.bounding_box(timeout=ACTION_TIMEOUT_MS)
        if box is None:
            raise ValueError("an element to drag is no longer visible")
        ends.append((box["x"] + box["width"] / 2, box["y"] + box["height"] / 2))
    (x, y), (to_x, to_y) = ends
    mouse = manager.page.mouse
    async with track_pointer(manager.page):
        await mouse.move(x, y)
        await mouse.down()
        try:
            # Several moves: sortable lists react to the path, not just to the drop.
            # Drawing and sliders sample it, so a long drag needs more of them.
            steps = drag_steps(math.hypot(to_x - x, to_y - y))
            await mouse.move(to_x, to_y, steps=steps)
        finally:
            await mouse.up()
    manager.log_action("drag_at", x=x, y=y, to_x=to_x, to_y=to_y, steps=steps)


End = int | tuple[float, float]


def one_end(
    id_name: str, element_id: Any, x_name: str, x: Any, y_name: str, y: Any, action: str = "drag"
) -> End:
    """One end of an action: an element number, or a position given as both coordinates."""
    if element_id is not None and x is None and y is None:
        try:
            return int(element_id)
        except (TypeError, ValueError):
            raise ValueError(
                f"{id_name} must be a number shown on the screenshot, not {element_id!r}"
            ) from None
    if element_id is None and x is not None and y is not None:
        return (x, y)
    raise ValueError(f"{action} needs either {id_name}, or both {x_name} and {y_name}")


async def drag_ends(manager: BrowserManager, start: End, drop: End) -> None:
    """Drag from one end to the other. Raises ElementError for an unknown or stale number."""
    source = await manager.resolve_element(start) if isinstance(start, int) else start
    dest = await manager.resolve_element(drop) if isinstance(drop, int) else drop
    if isinstance(source, tuple) or isinstance(dest, tuple):
        await drag_points(manager, source, dest)
        return
    source_desc = await manager.codegen_target(source)
    dest_desc = await manager.codegen_target(dest)
    async with track_pointer(manager.page):
        await source.drag_to(dest, timeout=ACTION_TIMEOUT_MS)
    manager.log_action("drag", source_desc, dest=dest_desc)


async def screenshot_center(manager: BrowserManager, locator: Locator) -> tuple[int, int] | None:
    """Where an element's center is on the screenshot, as click(x, y) takes it."""
    try:
        box = await locator.bounding_box(timeout=1000)
        if box is None:
            return None
        scale = image_scale(manager)
        return (
            round((box["x"] + box["width"] / 2) * scale),
            round((box["y"] + box["height"] / 2) * scale),
        )
    except (PlaywrightError, KeyError, TypeError):
        return None


# Reading a state is instant, unless the page removed the element.
STATE_TIMEOUT_MS = 1_000
CHECKED_JS = "el => el.checked"

# What a real click at the input's centre would hit: "self" (the input or one of
# its labels), "standin" (a styled replacement right next to it), or "covered"
# (something unrelated, such as a modal, sits on top).
CHECK_HIT_JS = """
el => {
    const parentOf = (n) =>
        n.parentElement || (n.parentNode instanceof ShadowRoot ? n.parentNode.host : null);
    const contains = (a, n) => {
        for (let c = n; c; c = c instanceof ShadowRoot ? c.host : (c.assignedSlot || c.parentNode)) {
            if (c === a) return true;
        }
        return false;
    };
    const r = el.getBoundingClientRect();
    const root = el.getRootNode();
    const probe = typeof root.elementFromPoint === 'function' ? root : document;
    const hit = probe.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (!hit) return 'covered';
    if (contains(el, hit)) return 'self';
    if (Array.from(el.labels || []).some((l) => contains(l, hit))) return 'self';
    let anc = el;
    for (let i = 0; i < 3; i++) {
        const up = parentOf(anc);
        if (!up || up === document.body || up === document.documentElement) break;
        anc = up;
    }
    return anc !== el && contains(anc, hit) ? 'standin' : 'covered';
}
"""


async def _set_checked(
    manager: BrowserManager, element: Locator, element_id: int, check: bool
) -> bool:
    """Put a checkbox or radio button in the wanted state; whether it is checked afterwards."""
    input_type = await element.evaluate(
        "el => el.tagName.toLowerCase() === 'input' ? (el.type || '').toLowerCase() : ''",
        timeout=ACTION_TIMEOUT_MS,
    )
    if input_type not in ("checkbox", "radio"):
        raise ValueError(
            f"Element {element_id} is not a checkbox or radio button. "
            "check_checkbox only works on those inputs."
        )
    if not check and input_type == "radio":
        raise ValueError(
            f"Element {element_id} is a radio button, which cannot be unchecked. "
            "Select a different radio in the group instead."
        )
    await element.scroll_into_view_if_needed(timeout=ACTION_TIMEOUT_MS)
    hit = await element.evaluate(CHECK_HIT_JS, timeout=ACTION_TIMEOUT_MS)
    if hit == "self":
        # Not check()/uncheck(): when the page replaces the box on click, those wait out
        # the whole timeout for the old one.
        if await element.evaluate(CHECKED_JS, timeout=ACTION_TIMEOUT_MS) != check:
            async with track_pointer(manager.page):
                await element.click(timeout=ACTION_TIMEOUT_MS)
    elif hit == "standin":
        # The real input is hidden under a styled replacement, so a mouse
        # click would land on the replacement. Click the input directly,
        # only when its state needs to change, so it stays idempotent.
        if await element.evaluate(CHECKED_JS, timeout=ACTION_TIMEOUT_MS) != check:
            await element.dispatch_event("click", timeout=ACTION_TIMEOUT_MS)
    else:
        raise ValueError(
            f"Element {element_id} is covered by another element (for example a "
            "dialog or banner). Close or dismiss it first."
        )
    return bool(await element.evaluate(CHECKED_JS, timeout=STATE_TIMEOUT_MS))


async def set_checkbox(
    manager: BrowserManager, element: Locator, element_id: int, check: bool
) -> None:
    """Check or uncheck, coping with a page that re-renders the box while it is being set."""
    try:
        is_checked = await _set_checked(manager, element, element_id, check)
    except PlaywrightError:
        # Setting a state is idempotent, so try once more on the element it is now.
        try:
            element = await manager.resolve_element(element_id)
        except ElementError:
            raise ValueError(
                f"The page replaced element {element_id} while it was being changed, so its "
                "state is unknown. Take a screenshot() before trying again."
            ) from None
        is_checked = await _set_checked(manager, element, element_id, check)
    if is_checked != check:
        raise ValueError(
            f"Element {element_id} did not change: checked is still {is_checked}. "
            "The page may be preventing the change."
        )


# Scrolls the page or, when the page itself cannot move that way, the largest panel on
# screen that can. Returns how far it moved and which panel it was.
SCROLL_JS = """
([dx, dy, fit]) => {
    const page = document.scrollingElement || document.documentElement;
    const move = (el, x, y) => {
        const from = [el.scrollLeft, el.scrollTop];
        el.scrollBy({left: x, top: y, behavior: 'instant'});
        return [Math.round(el.scrollLeft - from[0]), Math.round(el.scrollTop - from[1])];
    };
    let moved = move(page, dx, dy);
    if (moved[0] || moved[1]) return {moved, panel: null};

    const panels = [];
    const walk = root => {
        for (const el of root.querySelectorAll('*')) {
            if (el.shadowRoot) walk(el.shadowRoot);
            if (el === page || el === document.body) continue;
            const over = dy ? el.scrollHeight - el.clientHeight : el.scrollWidth - el.clientWidth;
            if (over <= 1 || !el.clientHeight || !el.clientWidth) continue;
            const style = getComputedStyle(el);
            if (!/auto|scroll|overlay/.test(dy ? style.overflowY : style.overflowX)) continue;
            const r = el.getBoundingClientRect();
            const width = Math.min(r.right, innerWidth) - Math.max(r.left, 0);
            const height = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0);
            if (width <= 0 || height <= 0 || style.visibility !== 'visible') continue;
            const at = [Math.max(r.left, 0) + width / 2, Math.max(r.top, 0) + height / 2];
            panels.push({el, at, area: width * height});
        }
    };
    walk(document);
    panels.sort((a, b) => b.area - a.area);
    for (const {el, at} of panels) {
        // A named amount is meant for the whole page: keep some overlap in a small panel.
        const cap = (d, size) => fit ? Math.sign(d) * Math.min(Math.abs(d), size * 0.8) : d;
        moved = move(el, cap(dx, el.clientWidth), cap(dy, el.clientHeight));
        if (moved[0] || moved[1]) {
            const name = el.id ? '#' + el.id : el.className ? '.' + String(el.className).split(' ')[0] : '';
            return {moved, at, panel: '<' + el.tagName.toLowerCase() + '>' + (name ? ' ' + name : '')};
        }
    }
    return {moved: [0, 0], panel: null};
}
"""


async def scroll_by(manager: BrowserManager, dx: int, dy: int, fit: bool = False) -> str | None:
    """Scroll the page, or a panel when the page cannot move; what moved, None if nothing did.

    ``fit`` keeps the step below the panel's own size, so nothing in it is skipped.
    """
    result = await manager.page.evaluate(SCROLL_JS, [dx, dy, fit])
    moved_x, moved_y = result["moved"]
    if not moved_x and not moved_y:
        return None
    if not result["panel"]:
        manager.log_action("scroll", dx=dx, dy=dy)
        return ""
    x, y = result["at"]
    manager.log_action("scroll_at", x=x, y=y, dx=moved_x, dy=moved_y)
    return f" inside {result['panel']} (moved {abs(moved_x or moved_y)}px)"


NOT_SCROLLED = "Nothing on screen can scroll {direction} any further"
