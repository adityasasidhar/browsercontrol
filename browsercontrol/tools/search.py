"""find(): search the whole page, off-screen content included, and scroll to a match."""

import logging
from typing import Any

from fastmcp import FastMCP
from fastmcp.utilities.types import Image

from browsercontrol.browser import browser
from browsercontrol.elements import ACTION_TIMEOUT_MS, ELEMENT_LABEL_JS, FIND_ATTR
from browsercontrol.firefox.attachment import FirefoxAttachment
from browsercontrol.tools._actions import screenshot_center
from browsercontrol.tools._firefox_mode import FIREFOX_NOTICES, firefox_call
from browsercontrol.tools._summary import get_screenshot_with_summary

logger = logging.getLogger(__name__)

MAX_MATCHES = 50
MAX_LISTED = 15

# Runs in one frame. Tags matching, rendered elements (scrolled away or not)
# with FIND_ATTR and describes them. Text matches are the deepest elements
# holding the text; role matches use the element's explicit or implicit role.
FIND_JS = (
    r"""
({query, role, attr, prefix, limit}) => {
"""
    + ELEMENT_LABEL_JS
    + r"""
    const all = [];
    const walk = root => {
        for (const el of root.querySelectorAll('*')) {
            all.push(el);
            if (el.shadowRoot) walk(el.shadowRoot);
        }
    };
    walk(document);
    for (const el of all) el.removeAttribute(attr);

    const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'HEAD', 'META', 'TITLE',
                          'LINK', 'HTML', 'BODY']);
    const roleOf = el => {
        const explicit = (el.getAttribute('role') || '').split(' ')[0];
        if (explicit) return explicit;
        const tag = el.tagName.toLowerCase();
        const type = (el.getAttribute('type') || 'text').toLowerCase();
        if (tag === 'a' && el.hasAttribute('href')) return 'link';
        if (tag === 'button') return 'button';
        if (tag === 'select') return 'combobox';
        if (tag === 'textarea') return 'textbox';
        if (/^h[1-6]$/.test(tag)) return 'heading';
        if (tag === 'img') return 'img';
        if (tag === 'table') return 'table';
        if (tag === 'nav') return 'navigation';
        if (tag === 'input') {
            if (['button', 'submit', 'reset', 'image'].includes(type)) return 'button';
            if (['checkbox', 'radio'].includes(type)) return type;
            if (type === 'search') return 'searchbox';
            return 'textbox';
        }
        return '';
    };
    const rendered = el => {
        const style = getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    const q = clean(query).toLowerCase();
    const hits = text => !q || text.toLowerCase().includes(q);

    const matches = [];
    for (const el of all) {
        if (SKIP.has(el.tagName)) continue;
        const actualRole = roleOf(el);
        if (role && actualRole !== role) continue;
        if (!role && !q) continue;
        const label = controlLabel(el);
        const text = clean(visibleText(el));
        const value = ['INPUT', 'TEXTAREA'].includes(el.tagName) && el.type !== 'password'
            ? el.value : '';
        const names = [label, el.getAttribute('placeholder'), el.getAttribute('title'), value]
            .map(clean).filter(Boolean);
        // Without a role filter, prefer the deepest holder of visible text.
        const textMatches = hits(text) && (role ||
            !Array.from(el.children).some(child => hits(clean(visibleText(child)))));
        if (!textMatches && !names.some(hits)) continue;
        if (!rendered(el)) continue;
        const exact = Boolean(q) && (textMatches && text.toLowerCase() === q ||
            names.some(name => name.toLowerCase() === q));
        matches.push({el, role: actualRole, text: label || text || names[0] || '', exact});
    }
    matches.sort((a, b) => Number(b.exact) - Number(a.exact));
    return matches.slice(0, limit).map(({el, role, text, exact}, i) => {
        const tagValue = prefix + i;
        el.setAttribute(attr, tagValue);
        return {
            tag: tagValue,
            name: el.tagName.toLowerCase(),
            role,
            text: text.substring(0, 80),
            exact,
        };
    });
}
"""
)

# Runs on a match after the screenshot: the SoM ref of the match itself, its
# closest marked ancestor (across shadow roots), or its first marked descendant,
# plus whether it is inside the frame's viewport.
REF_JS = """
el => {
    let ref = null;
    let marked = null;
    for (let n = el; n && !ref; ) {
        if (n.nodeType === 1 && n.hasAttribute('data-bc-id')) {
            ref = n.getAttribute('data-bc-id');
            marked = n;
        }
        n = n.parentNode instanceof ShadowRoot ? n.parentNode.host : n.parentNode;
    }
    if (!ref) {
        const inner = el.querySelector('[data-bc-id]');
        ref = inner ? inner.getAttribute('data-bc-id') : null;
    }
    const r = el.getBoundingClientRect();
    const inView = r.bottom > 0 && r.right > 0 && r.top < window.innerHeight
        && r.left < window.innerWidth;
    // The match is a small part of what is numbered, so acting on the number may miss it.
    const area = b => b.width * b.height;
    const part = Boolean(marked) && marked !== el
        && !marked.matches('a, button, label, summary, [role="button"], [role="link"]')
        && area(marked.getBoundingClientRect()) > 4 * area(r);
    return {ref, inView, part};
}
"""


Listed = list[tuple[int, dict[str, Any], dict[str, Any]]]


def _listed(matches: list[dict[str, Any]], nth: int) -> list[tuple[int, dict[str, Any]]]:
    """The matches to list (numbered from 1): the first ones, and the chosen one if further."""
    listed = list(enumerate(matches[:MAX_LISTED], start=1))
    if nth > MAX_LISTED:
        listed[-1] = (nth, matches[nth - 1])
    return listed


def _format_matches(
    listed: Listed,
    total: int,
    nth: int,
    what: str,
    query: str,
    role: str | None,
    ref_to_id: dict[Any, int],
) -> list[str]:
    """The find result: each listed match with its ID, or how to reach it.

    ``listed`` holds (number, match, info) where info is ``{ref, inView}`` from after
    the screenshot, so the ID is the one the agent sees.
    """
    lines = [f"Found {total} match(es) for {what}; scrolled to match {nth}."]
    for i, match, info in listed:
        element_id = ref_to_id.get(info["ref"]) if info.get("ref") else None
        label = f"{match['role'] or match['name']} {match['text']!r}"
        if element_id is not None:
            where = f"element [{element_id}]"
            if (at := info.get("at")) is not None:
                where = f"on screen at x={at[0]}, y={at[1]}, inside {where}"
        elif info.get("inView"):
            at = info.get("at")
            where = "on screen" + (f" at x={at[0]}, y={at[1]}" if at else "") + ", not numbered"
        else:
            role_arg = f", role={role!r}" if role else ""
            where = f"off-screen; find({query!r}{role_arg}, nth={i}) scrolls to it"
        marker = "  <- scrolled here" if i == nth else ""
        lines.append(f"  {i}. {label} -> {where}{marker}")
    if total > MAX_LISTED:
        lines.append(f"  ... and {total - MAX_LISTED} more")
    return lines


def _describe(query: str, role: str | None) -> str:
    what = f"{role} " if role else ""
    return what + (repr(query) if query else "elements")


def register_search_tools(mcp: FastMCP) -> None:
    """Register the find tool with the MCP server."""

    async def _ff_find(
        firefox: FirefoxAttachment, query: str, role: str | None, nth: int
    ) -> tuple[str, Image]:
        try:
            matches = await firefox.find_all(query, role or "", MAX_MATCHES)
            matches.sort(key=lambda match: not match["exact"])
            matches = matches[:MAX_MATCHES]
            what = _describe(query, role)
            if not matches:
                image, summary = await get_screenshot_with_summary(browser)
                return f"No matches for {what}.\n\n{summary}", image

            nth = min(max(nth, 1), len(matches))
            chosen = matches[nth - 1]
            await firefox.find_reveal(chosen["frameId"], chosen["tag"])
            await browser.settle(1000)

            image, summary = await get_screenshot_with_summary(browser)
            ref_to_id = {entry.get("_ref"): eid for eid, entry in browser.get_element_map().items()}
            listed: Listed = []
            for i, match in _listed(matches, nth):
                try:
                    info = await firefox.find_reveal(match["frameId"], match["tag"], scroll=False)
                except FIREFOX_NOTICES:
                    raise
                except Exception:
                    info = {"ref": None, "inView": False}
                listed.append((i, match, info))
            lines = _format_matches(listed, len(matches), nth, what, query, role, ref_to_id)
            return "\n".join(lines) + f"\n\n{summary}", image
        except FIREFOX_NOTICES:
            raise
        except Exception as e:
            logger.error(f"Find failed: {e}")
            raise RuntimeError(f"Find failed: {e}") from None

    @mcp.tool()
    async def find(query: str, role: str | None = None, nth: int = 1) -> str | tuple[str, Image]:
        """
        Search the whole page, out of view included, and scroll to a match.

        Matches visible text, labels, placeholders, titles, alt text and field values, exact
        matches first. Lists matches with their number, else the x, y to click or drag.

        Args:
            query: Text to look for; may be empty with role
            role: ARIA role to match, e.g. "button", "link", "textbox"
            nth: Which match to scroll to, from 1
        """
        if not query and not role:
            raise RuntimeError("Find failed: Give a query, a role, or both.")
        if (firefox := browser.firefox) is not None:
            return await firefox_call(browser, _ff_find(firefox, query, role, nth))
        try:
            await browser.ensure_started()
            page = browser.page

            matches: list[dict[str, Any]] = []
            for index, frame in enumerate(page.frames):
                try:
                    found = await frame.evaluate(
                        FIND_JS,
                        {
                            "query": query,
                            "role": role or "",
                            "attr": FIND_ATTR,
                            "prefix": f"f{index}-",
                            "limit": MAX_MATCHES,
                        },
                    )
                except Exception as e:
                    logger.debug(f"find skipped frame {frame.url}: {e}")
                    continue
                matches += [{**m, "frame": frame} for m in found]

            matches.sort(key=lambda match: not match["exact"])
            matches = matches[:MAX_MATCHES]

            what = _describe(query, role)
            if not matches:
                image, summary = await get_screenshot_with_summary(browser)
                return f"No matches for {what}.\n\n{summary}", image

            nth = min(max(nth, 1), len(matches))
            chosen = matches[nth - 1]
            chosen_loc = chosen["frame"].locator(f'[{FIND_ATTR}="{chosen["tag"]}"]')
            await chosen_loc.scroll_into_view_if_needed(timeout=ACTION_TIMEOUT_MS)
            await browser.settle(1000)

            image, summary = await get_screenshot_with_summary(browser)
            ref_to_id = {entry.get("_ref"): eid for eid, entry in browser.get_element_map().items()}
            listed: Listed = []
            for i, match in _listed(matches, nth):
                loc = match["frame"].locator(f'[{FIND_ATTR}="{match["tag"]}"]')
                try:
                    info = await loc.evaluate(REF_JS)
                except Exception:
                    info = {"ref": None, "inView": False}
                if info.get("inView") and (info.get("part") or info.get("ref") not in ref_to_id):
                    info["at"] = await screenshot_center(browser, loc)
                listed.append((i, match, info))
            lines = _format_matches(listed, len(matches), nth, what, query, role, ref_to_id)
            return "\n".join(lines) + f"\n\n{summary}", image

        except Exception as e:
            logger.error(f"Find failed: {e}")
            raise RuntimeError(f"Find failed: {e}")

    logger.debug("Registered search tools")
