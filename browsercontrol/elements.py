"""Set of Marks element collection and resolution.

Collection runs inside every frame of the page (cross-origin frames included,
via Playwright's ``page.frames``), recurses into open shadow roots, and tags each
kept element with a ``data-bc-id`` attribute. Resolution later finds the element
again by that attribute through a frame-scoped locator, which pierces shadow DOM,
so an action reaches the element that was numbered rather than whatever happens
to sit at its old screen position.
"""

import asyncio
import logging
import re
from collections.abc import Hashable, Sequence
from typing import Any

from playwright.async_api import BrowserContext, Frame, Locator, Page
from playwright.async_api import Error as PlaywrightError

logger = logging.getLogger(__name__)

ATTR = "data-bc-id"
# Persistent per-node tag: set once, kept across collections, so a node that is
# still on the page keeps its stable ID (stable_ids.py).
KEY_ATTR = "data-bc-key"

# A box that drifts further than this between screenshot and action counts as moved.
MOVE_TOLERANCE_PX = 3.0

# Pause before re-measuring a moved element, to tell an element that is still
# animating (acceptable) from one that moved and settled somewhere else (stale).
SETTLE_DELAY_S = 0.15

# A second, different pause before confirming an element has settled. A
# back-and-forth animation sits at the same spot just before and just after it
# reverses, so two samples can match while it is still moving; a third sample
# at a different spacing tells them apart.
CONFIRM_DELAY_S = 0.1

# Upper bound for one element action, so an overlay that appears after the
# screenshot fails fast instead of waiting out Playwright's 30s default.
ACTION_TIMEOUT_MS = 10_000

ElementMap = dict[int, dict[str, Any]]

# Shared by collection, target verification, and find(). Read labels in the
# control's own DOM tree so the same markup works inside frames and shadow roots.
ELEMENT_LABEL_JS = r"""
    const clean = value => (value || '').replace(/\s+/g, ' ').trim();
    // SVG elements have no innerText: use the text drawn in them, else their own <title>.
    function visibleText(el) {
        if (!(el instanceof SVGElement)) return el.innerText || '';
        if (el.matches('text, text *')) return el.textContent;
        const drawn = Array.from(el.querySelectorAll('text'))
            .filter(node => node.getClientRects().length).map(node => node.textContent).join(' ');
        const title = el.querySelector(':scope > title');
        return drawn || (title ? title.textContent : '');
    }
    function controlLabel(el) {
        const refs = clean(el.getAttribute('aria-labelledby'));
        if (refs) {
            const root = el.getRootNode();
            const label = clean(refs.split(' ').map(id => {
                const node = root.getElementById(id);
                return node && (node.getAttribute('aria-label') || node.textContent);
            }).join(' '));
            if (label) return label;
        }
        const label = clean(el.getAttribute('aria-label')) ||
            clean(Array.from(el.labels || [], node => node.innerText || node.textContent).join(' '));
        if (label) return label;
        if (el.tagName === 'INPUT' && ['button', 'submit', 'reset'].includes(el.type)) {
            return clean(el.value) || (el.type === 'submit' ? 'Submit' : el.type === 'reset' ? 'Reset' : '');
        }
        return clean(el.getAttribute('alt'));
    }
"""

# JS expression (over ``el``) identifying what an element is, recorded at
# collection and compared at resolution, so a node a framework recycled for
# different content is refused. Mask digits in visible text to tolerate counters,
# but preserve them in labels, IDs and links that can distinguish targets.
FINGERPRINT_EXPR = """JSON.stringify([
    el.tagName, el.id || '', el.getAttribute('role') || '', el.getAttribute('href') || '',
    el.getAttribute('name') || '', controlLabel(el), el.getAttribute('type') || '',
    el.getAttribute('placeholder') || '', el.title || '',
    clean(visibleText(el)).substring(0, 80).replace(/[0-9]+/g, '#')
])"""

# Init script: remember which elements a page gives a click handler, since listeners added
# from JavaScript leave no trace that collection could see. A Proxy keeps the native
# function's name, length and source text.
WATCH_CLICKS_JS = """
(() => {
    const NAME = Symbol.for('browsercontrol.clickable');
    if (window[NAME]) return;
    const clickable = new WeakSet();
    Object.defineProperty(window, NAME, {value: clickable});
    const TYPES = new Set(['click', 'dblclick', 'mousedown', 'pointerdown']);
    const proto = EventTarget.prototype;
    proto.addEventListener = new Proxy(proto.addEventListener, {
        apply(add, target, args) {
            if (args[1] && target instanceof Element && TYPES.has(String(args[0]))) {
                clickable.add(target);
            }
            return Reflect.apply(add, target, args);
        }
    });
})()
"""

# Runs inside one frame. Takes a ref prefix, returns that frame's viewport size
# and the visible, unobscured interactive elements in frame-local coordinates.
COLLECT_JS = (
    """
(prefix) => {
"""
    + ELEMENT_LABEL_JS
    + """
    const ATTR = 'data-bc-id';
    const KEY = 'data-bc-key';
    // Keys seen in this walk: a node the page cloned carries its original's key.
    const seenKeys = new Set();
    const SELECTOR = [
        'a[href]', 'button', 'input:not([type="hidden"])', 'select', 'textarea', 'summary',
        '[role="button"]', '[role="link"]', '[role="menuitem"]', '[role="tab"]',
        '[role="checkbox"]', '[role="radio"]', '[role="switch"]', '[role="option"]',
        '[role="combobox"]', '[role="textbox"]', '[onclick]',
        '[tabindex]:not([tabindex="-1"])', 'label[for]',
        '[contenteditable=""]', '[contenteditable="true"]'
    ].join(',');
    const SKIP = new Set(['HTML', 'HEAD', 'BODY', 'SCRIPT', 'STYLE', 'META', 'LINK',
                          'NOSCRIPT', 'TEMPLATE', 'TITLE', 'BR']);
    // Inputs that sites routinely make transparent and cover with a styled
    // stand-in; they still work through check()/set_input_files().
    const TRANSPARENT_OK = new Set(['checkbox', 'radio', 'file']);
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const out = [];
    let n = 0;

    const parentOf = (el) =>
        el.parentElement || (el.parentNode instanceof ShadowRoot ? el.parentNode.host : null);

    // Elements the page made clickable from JavaScript only.
    const CONTROL = 'a[href], button, summary, label, [role="button"], [role="link"]';
    const clickable = window[Symbol.for('browsercontrol.clickable')];
    const hasHandler = (el) =>
        typeof el.onclick === 'function' || Boolean(clickable && clickable.has(el));

    function isCandidate(el) {
        if (el.matches(SELECTOR)) return true;
        // Framework click handlers leave no attribute behind. A pointer cursor that
        // starts on this element, rather than being inherited, marks a clickable root.
        if (getComputedStyle(el).cursor !== 'pointer') return false;
        const parent = parentOf(el);
        return !parent || getComputedStyle(parent).cursor !== 'pointer';
    }

    const isTransparentOk = (el) =>
        el.tagName === 'INPUT' && TRANSPARENT_OK.has((el.type || '').toLowerCase());

    function isRendered(el, rect, transparentOk) {
        if (rect.width < 1 || rect.height < 1) return false;
        if (rect.bottom <= 0 || rect.right <= 0 || rect.top >= vh || rect.left >= vw) return false;
        if (typeof el.checkVisibility === 'function') {
            return el.checkVisibility({visibilityProperty: true, opacityProperty: !transparentOk});
        }
        const style = getComputedStyle(el);
        if (style.visibility === 'hidden' || style.visibility === 'collapse') return false;
        return transparentOk || style.opacity !== '0';
    }

    // Flat-tree containment: follows slots and shadow hosts, unlike Node.contains.
    function composedContains(el, node) {
        for (let cur = node; cur; cur = cur instanceof ShadowRoot ? cur.host : (cur.assignedSlot || cur.parentNode)) {
            if (cur === el) return true;
        }
        return false;
    }

    // A styled stand-in for a transparent input lives next to it; anything that
    // covers it from further away (a modal, a cookie banner) hides it for real.
    function isNearby(el, hit) {
        if (Array.from(el.labels || []).some((l) => composedContains(l, hit))) return true;
        let anc = el;
        for (let i = 0; i < 3; i++) {
            const up = parentOf(anc);
            if (!up || up === document.body || up === document.documentElement) break;
            anc = up;
        }
        return anc !== el && composedContains(anc, hit);
    }

    function isUnobscured(el, rect, transparentOk) {
        const root = el.getRootNode();
        const probe = typeof root.elementFromPoint === 'function' ? root : document;
        const l = Math.max(rect.left, 0), r = Math.min(rect.right, vw);
        const t = Math.max(rect.top, 0), b = Math.min(rect.bottom, vh);
        const ix = Math.min(4, (r - l) / 4), iy = Math.min(4, (b - t) / 4);
        const points = [[(l + r) / 2, (t + b) / 2], [l + ix, t + iy], [r - ix, t + iy],
                        [l + ix, b - iy], [r - ix, b - iy]];
        for (const [x, y] of points) {
            const hit = probe.elementFromPoint(x, y);
            if (hit && composedContains(el, hit)) return true;
            if (hit && transparentOk && isNearby(el, hit)) return true;
        }
        return false;
    }

    const fingerprint = (el) => """
    + FINGERPRINT_EXPR
    + """;

    // Tag-and-position path from the document (through shadow hosts), so an
    // element a framework re-rendered as a new node can still be recognized.
    function domPath(el) {
        const parts = [];
        for (let cur = el; cur && parts.length < 32; cur = parentOf(cur)) {
            const parent = cur.parentNode;
            let index = 0;
            if (parent && parent.children) {
                for (const sib of parent.children) {
                    if (sib === cur) break;
                    if (sib.tagName === cur.tagName) index += 1;
                }
            }
            parts.push(cur.tagName.toLowerCase() + ':' + index + (parent instanceof ShadowRoot ? '^' : ''));
        }
        return parts.reverse().join('/');
    }

    function nodeKey(el, ref) {
        let key = el.getAttribute(KEY);
        if (!key || seenKeys.has(key)) {
            key = ref;
            el.setAttribute(KEY, key);
        }
        seenKeys.add(key);
        return key;
    }

    function describe(el, rect, ref) {
        const text = visibleText(el).trim().substring(0, 80);
        const className = typeof el.className === 'string' ? el.className : el.getAttribute('class');
        return {
            ref: ref,
            x: rect.left, y: rect.top, width: rect.width, height: rect.height,
            tag: el.tagName.toLowerCase(),
            type: el.type || el.tagName.toLowerCase(),
            text: (controlLabel(el) || text || el.placeholder || el.title || '').substring(0, 80),
            href: el.href || '',
            id: el.id || null,
            className: className || null,
            disabled: el.matches(':disabled') || el.getAttribute('aria-disabled') === 'true',
            fp: fingerprint(el),
            key: nodeKey(el, ref),
            path: domPath(el)
        };
    }

    // A handler alone may belong to a wrapper that listens for its children (event
    // delegation) or to a part of a control that has its own number: neither is a target.
    const GROUPS = new Set(['UL', 'OL', 'DL', 'TABLE', 'THEAD', 'TBODY', 'FORM', 'NAV', 'MAIN',
                            'HEADER', 'FOOTER']);
    function isHandlerTarget(el, rect) {
        if (GROUPS.has(el.tagName) || wrappers.has(el) || rect.width * rect.height > vw * vh / 4) return false;
        for (let up = parentOf(el); up; up = parentOf(up)) {
            if (up.matches(CONTROL)) return false;
        }
        return true;
    }

    function consider(el, candidate) {
        if (!candidate && !handled.has(el)) return;
        // Leave rich-text editors' own DOM alone: tagging nodes inside them
        // trips their mutation observers, which re-render and drop the tag.
        const parent = parentOf(el);
        if (parent && parent.isContentEditable) return;
        const rect = el.getBoundingClientRect();
        if (!candidate && !isHandlerTarget(el, rect)) return;
        const transparentOk = isTransparentOk(el);
        if (!isRendered(el, rect, transparentOk)) return;
        if (!isUnobscured(el, rect, transparentOk)) return;
        n += 1;
        const ref = prefix + '-' + n;
        el.setAttribute(ATTR, ref);
        out.push(describe(el, rect, ref));
    }

    const handled = new Set(); // Elements with a click handler and nothing else to tell.
    const wrappers = new Set(); // Elements around something clickable.
    const found = []; // [element, whether it is a candidate without its handler]

    function walk(root) {
        for (const el of root.querySelectorAll('*')) {
            if (el.hasAttribute(ATTR)) el.removeAttribute(ATTR);
            if (!SKIP.has(el.tagName)) {
                const candidate = isCandidate(el);
                if (!candidate && hasHandler(el)) handled.add(el);
                if (candidate || handled.has(el)) found.push([el, candidate]);
            }
            if (el.shadowRoot) walk(el.shadowRoot);
        }
    }

    walk(document);
    if (handled.size) {
        for (const [el] of found) {
            if (!el.getClientRects().length) continue;
            for (let up = parentOf(el); up && !wrappers.has(up); up = parentOf(up)) wrappers.add(up);
        }
    }
    for (const [el, candidate] of found) consider(el, candidate);
    // One token per document, kept while it lives, so a new document is
    // recognized even when none of its elements look new (stable_ids.py).
    const DOC = Symbol.for('browsercontrol.doc');
    if (!window[DOC]) window[DOC] = prefix;
    return {vw: vw, vh: vh, elements: out, doc: window[DOC]};
}
"""
)

# Runs in the parent frame on an <iframe>. Takes boxes in the iframe's content
# coordinates and maps them into the parent frame's coordinates. A box counts as
# visible only if the parent shows the iframe itself at one of its sample points,
# so an overlay in the parent (a modal over an embed) hides the frame's elements,
# as does a box scrolled outside the iframe or outside the parent's viewport.
FRAME_HIT_JS = """
(owner, boxes) => {
    const s = getComputedStyle(owner);
    const r = owner.getBoundingClientRect();
    const ox = r.left + owner.clientLeft + parseFloat(s.paddingLeft || '0');
    const oy = r.top + owner.clientTop + parseFloat(s.paddingTop || '0');
    const cw = owner.clientWidth - parseFloat(s.paddingLeft || '0') - parseFloat(s.paddingRight || '0');
    const ch = owner.clientHeight - parseFloat(s.paddingTop || '0') - parseFloat(s.paddingBottom || '0');
    const root = owner.getRootNode();
    const probe = typeof root.elementFromPoint === 'function' ? root : document;
    const vw = window.innerWidth, vh = window.innerHeight;
    return boxes.map(([x, y, w, h]) => {
        const box = [x + ox, y + oy, w, h];
        const l = Math.max(box[0], ox, 0), rr = Math.min(box[0] + w, ox + cw, vw);
        const t = Math.max(box[1], oy, 0), b = Math.min(box[1] + h, oy + ch, vh);
        if (rr - l < 1 || b - t < 1) return {box: box, visible: false};
        const ix = Math.min(4, (rr - l) / 4), iy = Math.min(4, (b - t) / 4);
        const points = [[(l + rr) / 2, (t + b) / 2], [l + ix, t + iy], [rr - ix, t + iy],
                        [l + ix, b - iy], [rr - ix, b - iy]];
        const visible = points.some(([px, py]) => probe.elementFromPoint(px, py) === owner);
        return {box: box, visible: visible};
    });
}
"""

# Matches the tag attribute as page.content() serializes it.
# find() tags its matches with this attribute; strip it alongside the SoM tags.
FIND_ATTR = "data-bc-find"

_ATTR_RE = re.compile(r"\s(?:" + ATTR + "|" + KEY_ATTR + "|" + FIND_ATTR + r')="[^"]*"')


async def watch_clicks(target: BrowserContext | Page) -> None:
    """Make every document opened from now on remember its elements' click handlers."""
    try:
        await target.add_init_script(WATCH_CLICKS_JS)
    except PlaywrightError as e:
        logger.debug(f"Could not watch click handlers: {e}")


def strip_marks(html: str) -> str:
    """Remove the Set of Marks tags from serialized HTML before showing or saving it."""
    return _ATTR_RE.sub("", html)


class ElementError(Exception):
    """An element ID could not be turned into a live element."""


class ElementNotFoundError(ElementError):
    """The ID is not in the current page's element map."""

    def __init__(self, element_id: int, valid_ids: list[int]) -> None:
        super().__init__(f"Element {element_id} not found. Valid IDs: {valid_ids[:20]}")


class StaleElementError(ElementError):
    """The ID was valid for the last screenshot, but the page has changed since."""

    def __init__(self, element_id: int, reason: str) -> None:
        super().__init__(
            f"Element {element_id} is stale ({reason}). "
            "The page changed since the last screenshot; use the IDs in the fresh one below."
        )


async def _to_main_viewport(
    frame: Frame, boxes: list[list[float]]
) -> list[tuple[list[float], bool]] | None:
    """Map frame-local boxes into main-viewport coordinates, hit-testing every ancestor.

    Walks up the frame chain, measuring each <iframe> from inside its own parent
    frame (getBoundingClientRect, not Playwright's bounding_box(), which is off by
    the border for frames nested in cross-origin frames). Returns each box with
    whether it is actually visible through every ancestor, or None when a frame
    in the chain is gone.
    """
    visible = [True] * len(boxes)
    current = frame
    while current.parent_frame is not None and any(visible):
        try:
            owner = await current.frame_element()
            hits = await owner.evaluate(FRAME_HIT_JS, boxes)
        except PlaywrightError as e:
            logger.debug(f"Skipping frame {frame.url}: {e}")
            return None
        boxes = [hit["box"] for hit in hits]
        visible = [v and hit["visible"] for v, hit in zip(visible, hits, strict=True)]
        current = current.parent_frame
    return list(zip(boxes, visible, strict=True))


def _place(
    raw: dict[str, Any], box: list[float], frame: Hashable, doc: str | None = None
) -> dict[str, Any]:
    """Build a map entry from a frame-local element and its main-viewport box."""
    elem = {k: v for k, v in raw.items() if k not in ("ref", "fp", "key", "path")}
    elem["x"], elem["y"] = box[0], box[1]
    elem["centerX"] = elem["x"] + raw["width"] / 2
    elem["centerY"] = elem["y"] + raw["height"] / 2
    elem["_ref"] = raw["ref"]
    elem["_fp"] = raw.get("fp")
    elem["_key"] = raw.get("key")
    elem["_path"] = raw.get("path")
    elem["_doc"] = doc
    elem["_frame"] = frame
    # Frame-local box, for the staleness check. Comparing in the element's own
    # frame avoids Playwright's bounding_box(), which misplaces elements inside
    # cross-origin iframes by the iframe's border width.
    elem["_local"] = (raw["x"], raw["y"], raw["width"], raw["height"])
    return elem


async def collect_elements(page: Page, generation: int) -> tuple[list[dict[str, Any]], str | None]:
    """Collect and tag interactive elements across every frame of the page.

    Elements inside iframes are kept only where the iframe itself shows through
    every ancestor frame, so nothing hidden behind a parent-page overlay or
    scrolled out of the main viewport gets a number.

    Return the main document token even if it has no visible controls.
    """
    collected: list[dict[str, Any]] = []
    main_doc: str | None = None
    for index, frame in enumerate(page.frames):
        try:
            result = await frame.evaluate(COLLECT_JS, f"g{generation}f{index}")
        except PlaywrightError as e:
            logger.debug(f"Element collection failed in frame {frame.url}: {e}")
            continue
        doc = result.get("doc")
        if frame.parent_frame is None:
            main_doc = doc
        raws = result["elements"]
        if not raws:
            continue
        local = [[r["x"], r["y"], r["width"], r["height"]] for r in raws]
        placed = await _to_main_viewport(frame, local)
        if placed is None:
            continue
        for raw, (box, visible) in zip(raws, placed, strict=True):
            if visible:
                collected.append(_place(raw, box, frame, doc))
    return collected, main_doc


# Frame-local [x, y, width, height] of an element plus its fingerprint.
LOCATE_JS = (
    "el => {"
    + ELEMENT_LABEL_JS
    + "const r = el.getBoundingClientRect(); return {rect: [r.x, r.y, r.width, r.height], "
    + "fp: "
    + FINGERPRINT_EXPR
    + "}; }"
)


def _moved(recorded: Sequence[float], live: Sequence[float]) -> bool:
    """True when the live frame-local box differs from the recorded one beyond the tolerance."""
    return any(abs(a - b) > MOVE_TOLERANCE_PX for a, b in zip(live, recorded, strict=True))


async def _measure(locator: Locator) -> dict[str, Any]:
    result: dict[str, Any] = await locator.evaluate(LOCATE_JS, timeout=ACTION_TIMEOUT_MS)
    return result


async def locate(element_id: int, elem_map: ElementMap) -> Locator:
    """Resolve an element ID to a locator, verifying it is still the element the screenshot showed.

    Raises ElementNotFoundError for unknown IDs and StaleElementError when the
    element was removed, duplicated, hidden, replaced by different content, or
    moved to a new resting place after the screenshot was taken. An element that
    is still animating is accepted.
    """
    entry = elem_map.get(element_id)
    if entry is None:
        raise ElementNotFoundError(element_id, list(elem_map))

    frame: Frame = entry["_frame"]
    if frame.is_detached():
        raise StaleElementError(element_id, "its frame was removed")

    locator = frame.locator(f'[{ATTR}="{entry["_ref"]}"]')
    try:
        count = await locator.count()
        if count == 0:
            raise StaleElementError(element_id, "it is no longer on the page")
        if count > 1:
            raise StaleElementError(element_id, "the page copied it, so the ID is ambiguous")
        locator = locator.first
        live = await _measure(locator)
    except PlaywrightError as e:
        raise StaleElementError(element_id, "it could not be located") from e

    rect = live["rect"]
    if rect[2] < 1 or rect[3] < 1:
        raise StaleElementError(element_id, "it is no longer visible")
    recorded_fp = entry.get("_fp")
    if recorded_fp is not None and live["fp"] != recorded_fp:
        raise StaleElementError(element_id, "its content changed")
    if _moved(entry["_local"], rect):
        # Still in motion: an animation, not a layout change. Let the action
        # proceed; Playwright waits for the element to be stable before acting.
        last = rect
        for delay in (SETTLE_DELAY_S, CONFIRM_DELAY_S):
            await asyncio.sleep(delay)
            try:
                again = (await _measure(locator))["rect"]
            except PlaywrightError as e:
                raise StaleElementError(element_id, "it could not be located") from e
            if _moved(last, again) or not _moved(entry["_local"], again):
                return locator
            last = again
        raise StaleElementError(element_id, "it moved")
    return locator
