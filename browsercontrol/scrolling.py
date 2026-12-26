"""Scroll what a reader would scroll: the page, or the box that holds the content in an app layout.

Many web apps never scroll the page itself: a main column with its own scrollbar does. Scrolling
``window`` there changes nothing, so the box is found by looking at what sits in the middle of the
viewport, as a mouse wheel over it would. The Firefox extension does the same (``scroll`` in
``extension/firefox/addon/content/actions.js``).
"""

from dataclasses import dataclass
from typing import Literal

from playwright.async_api import Page

# Scrolls by (dx, dy), or to an edge, and returns how far the content really moved. The innermost
# box under the middle of the viewport that can still scroll that way is used when the page can't
# scroll that way, or when the box is what the reader is looking at: it fills at least half of the
# viewport, or sits in a dialog. A small panel on an ordinary page doesn't trap the scroll.
SCROLL_JS = """
({dx, dy, edge}) => {
    const wantX = Math.sign(dx);
    const wantY = edge === 'top' ? -1 : edge === 'bottom' ? 1 : Math.sign(dy);
    const root = document.documentElement;
    const page = document.scrollingElement || root;
    const midX = innerWidth / 2, midY = innerHeight / 2;

    const parentOf = el =>
        el.parentElement || (el.parentNode instanceof ShadowRoot ? el.parentNode.host : null);
    const hasRoom = (el, axis, direction) => {
        const [pos, size, view] = axis === 'y'
            ? [el.scrollTop, el.scrollHeight, el.clientHeight]
            : [el.scrollLeft, el.scrollWidth, el.clientWidth];
        return size > view + 1 && (direction > 0 ? pos + view < size - 1 : pos > 0);
    };
    const canScroll = (el, axis, direction) => {
        const style = getComputedStyle(el);
        const overflow = axis === 'y' ? style.overflowY : style.overflowX;
        return /(auto|scroll|overlay)/.test(overflow) && hasRoom(el, axis, direction);
    };
    const eitherWay = (el, test) =>
        Boolean((wantY && test(el, 'y', wantY)) || (wantX && test(el, 'x', wantX)));

    // <body>'s overflow applies to the viewport unless <html> sets its own; only then is
    // <body> a scroll box in its own right.
    const rootOverflow = getComputedStyle(root).overflowY;
    const bodyIsBox = rootOverflow !== 'visible' && document.body !== page;
    const viewportOverflow = rootOverflow !== 'visible' || !document.body
        ? rootOverflow : getComputedStyle(document.body).overflowY;
    const pageScrolls = !/(hidden|clip)/.test(viewportOverflow) && eitherWay(page, hasRoom);

    let hit = document.elementFromPoint(midX, midY);
    while (hit && hit.shadowRoot) {
        const inner = hit.shadowRoot.elementFromPoint(midX, midY);
        if (!inner || inner === hit) break;
        hit = inner;
    }
    let box = null, inDialog = false;
    for (let el = hit; el && el !== root; el = parentOf(el)) {
        if (!box && (el !== document.body || bodyIsBox) && eitherWay(el, canScroll)) box = el;
        if (box && el.matches('dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"]')) {
            inDialog = true;
        }
    }
    const fillsHalf = el => {
        const r = el.getBoundingClientRect();
        const w = Math.min(r.right, innerWidth) - Math.max(r.left, 0);
        const h = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0);
        return w * h >= innerWidth * innerHeight / 2;
    };
    const target = box && (!pageScrolls || inDialog || fillsHalf(box)) ? box : page;

    const x = target.scrollLeft, y = target.scrollTop;
    // 'instant' overrides scroll-behavior: smooth, so the result is final when measured below.
    if (edge) target.scrollTo({top: edge === 'top' ? 0 : target.scrollHeight, behavior: 'instant'});
    else target.scrollBy({left: dx, top: dy, behavior: 'instant'});
    return {
        dx: Math.round(target.scrollLeft - x), dy: Math.round(target.scrollTop - y),
        box: target !== page, x: Math.round(midX), y: Math.round(midY),
    };
}
"""


@dataclass
class Scrolled:
    """How far the content moved, and the point over the inner box that moved, if one did."""

    dx: int
    dy: int
    over: tuple[int, int] | None = None

    @property
    def moved(self) -> bool:
        return bool(self.dx or self.dy)


async def scroll_page(
    page: Page, dx: int = 0, dy: int = 0, edge: Literal["top", "bottom"] | None = None
) -> Scrolled:
    """Scroll by (dx, dy) pixels, or to the top or bottom, and measure the result."""
    result = await page.evaluate(SCROLL_JS, {"dx": dx, "dy": dy, "edge": edge})
    over = (int(result["x"]), int(result["y"])) if result["box"] else None
    return Scrolled(int(result["dx"]), int(result["dy"]), over)


def describe_scroll(direction: str, pixels: int, result: Scrolled) -> str:
    """What a scroll by ``pixels`` did, in lower case, with the distance really covered."""
    if not result.moved:
        return (
            f"did not scroll {direction}: already at the end, or nothing in the middle of the "
            "page scrolls that way"
        )
    covered = max(abs(result.dx), abs(result.dy))
    if covered < pixels:
        return f"scrolled {direction} by {covered}px, to the end"
    return f"scrolled {direction} by {pixels}px"
