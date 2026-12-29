"""The page's visible text that the element list leaves out: instructions, prices, messages.

Small print is easy to misread in a downscaled screenshot, so results carry it as text too.
Only lines that are new since the last result are sent, which keeps repeated steps cheap.
"""

import logging

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

logger = logging.getLogger(__name__)

# How much of the new text one result carries, with and without a screenshot beside it.
MAX_CHARS = 600
MAX_CHARS_WITHOUT_IMAGE = 2000

# Runs in the main frame after a collection, whose tags tell it what the element list shows.
# Takes the number of characters to stop at and returns one line per block of text.
VISIBLE_TEXT_JS = r"""
(limit) => {
    const LISTED = '[data-bc-id]';
    const SKIP = new Set(['HEAD', 'SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'TITLE', 'SELECT',
                          'TEXTAREA', 'IFRAME']);
    const vw = window.innerWidth, vh = window.innerHeight;
    const lines = [];
    let size = 0, block = null, line = '', plain = false;

    function flush() {
        const text = line.replace(/\s+/g, ' ').trim();
        // A block whose every word is in the element list says nothing new.
        if (plain && text) { lines.push(text); size += text.length; }
        line = ''; plain = false;
    }

    function contains(el, node) {
        for (let cur = node; cur; cur = cur.assignedSlot || cur.parentNode || cur.host) {
            if (cur === el) return true;
        }
        return false;
    }

    function isShown(node, el) {
        const range = document.createRange();
        range.selectNodeContents(node);
        const root = el.getRootNode();
        for (const r of range.getClientRects()) {
            const l = Math.max(r.left, 0), t = Math.max(r.top, 0);
            const right = Math.min(r.right, vw), bottom = Math.min(r.bottom, vh);
            if (right - l < 1 || bottom - t < 1) continue;
            const hit = (root.elementFromPoint ? root : document)
                .elementFromPoint((l + right) / 2, (t + bottom) / 2);
            if (hit && (contains(el, hit) || contains(hit, el))) return true;
        }
        return false;
    }

    function walk(node, owner, listed) {
        for (const child of node.childNodes) {
            if (size > limit) return;
            if (child.nodeType === Node.TEXT_NODE) {
                const el = child.parentElement || node.host;
                if (!child.data.trim()) { line += ' '; continue; }
                if (!el || !isShown(child, el)) continue;
                if (owner !== block) { flush(); block = owner; }
                line += child.data;
                plain = plain || !listed;
            } else if (child.nodeType === Node.ELEMENT_NODE && !SKIP.has(child.tagName)) {
                if (child.tagName === 'BR') { flush(); continue; }
                const display = getComputedStyle(child).display;
                if (display !== 'contents' && typeof child.checkVisibility === 'function'
                    && !child.checkVisibility({opacityProperty: true})) continue;
                const cell = display === 'table-cell'; // A table row reads as one line.
                const inline = (cell || display === 'inline' || display === 'contents')
                    && child.tagName !== 'text';
                if (cell) line += ' ';
                const inner = inline ? owner : child;
                if (!inline) { flush(); block = inner; }
                walk(child.shadowRoot || child, inner, listed || child.matches(LISTED));
                if (!inline) { flush(); block = owner; }
            }
        }
    }

    if (document.body) walk(document.body, document.body, false);
    flush();
    return lines;
}
"""

# Read further than one result shows, so text left out for length is not taken for new later.
_READ_CHARS = 8000


async def visible_text(page: Page) -> list[str]:
    """Lines of text in view that no numbered element shows; empty if the page cannot be read."""
    try:
        lines = await page.evaluate(VISIBLE_TEXT_JS, _READ_CHARS)
    except PlaywrightError as e:
        logger.debug(f"Could not read the page's text: {e}")
        return []
    return [line for line in lines if isinstance(line, str)] if isinstance(lines, list) else []


def new_lines(previous: list[str] | None, current: list[str]) -> list[str]:
    """The lines of ``current`` that were not in ``previous``, in page order."""
    seen = set(previous or ())
    return [line for line in current if line not in seen]


def format_text(lines: list[str], limit: int, first: bool) -> str:
    """The text section of a result, or an empty string when there is nothing new."""
    if not lines:
        return ""
    out = ["Text on the page:" if first else "New text on the page:"]
    left = limit
    for line in lines:
        if len(line) > left:
            if left >= 40:
                out.append(f"  {line[:left]}…")
            out.append('  (more: get_page_content(format="text"))')
            break
        out.append(f"  {line}")
        left -= len(line)
    return "\n".join(out)
