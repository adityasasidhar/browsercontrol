"""Set of Marks against real headless Chromium or Firefox.

The unit tests mock Playwright, so they cannot tell whether an ID really reaches
the element it was drawn on. These tests serve fixture pages from a local server
(``127.0.0.1`` and ``localhost`` are different sites, so the iframe is truly
cross-origin) and drive the real tools. They use whichever browser the server
would (``BROWSER_EXECUTABLE_PATH``, Playwright's Chromium, or an installed Google
Chrome, or Playwright's Firefox with BROWSER_ENGINE=firefox) and skip when none
is available. They never download a browser.
"""

import threading
from collections.abc import AsyncIterator, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastmcp import FastMCP
from playwright.sync_api import sync_playwright

from browsercontrol.browser import BrowserManager
from browsercontrol.config import config
from browsercontrol.elements import ElementNotFoundError, StaleElementError, strip_marks
from browsercontrol.tools import (
    register_batch_tools,
    register_content_tools,
    register_devtools,
    register_form_tools,
    register_interaction_tools,
)


def _browser_available() -> bool:
    """Check the selected engine's launch candidates without downloading a browser."""
    if config.executable_path is not None:
        return config.executable_path.exists()
    try:
        with sync_playwright() as pw:
            if config.engine == "firefox":
                return Path(pw.firefox.executable_path).exists()
            if Path(pw.chromium.executable_path).exists():
                return True
            pw.chromium.launch(channel="chrome").close()
            return True
    except Exception:
        return False


pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(not _browser_available(), reason="selected browser is unavailable"),
]

FRAME_PAGE = """<!doctype html><body style="margin:0">
<input id="framed" placeholder="framed input">
<button id="xbtn" onclick="this.textContent='x-clicked'">cross button</button>
</body>"""

MAIN_PAGE = """<!doctype html><html><body style="margin:0;font:16px sans-serif">
<div id="log"></div>
<div id="host"></div>
<script>
  const root = document.getElementById('host').attachShadow({mode: 'open'});
  root.innerHTML = '<button id="shadow-btn">shadow button</button>';
  root.getElementById('shadow-btn').addEventListener('click',
      () => document.getElementById('log').textContent = 'shadow-clicked');
</script>

<div id="card" style="cursor:pointer;width:200px;padding:4px">
  <span>card title</span><span>card body</span>
</div>
<script>
  document.getElementById('card').addEventListener('click',
      () => document.getElementById('log').textContent = 'card-clicked');
</script>

<button id="invisible" style="visibility:hidden">invisible</button>
<button id="transparent" style="opacity:0">transparent</button>
<input id="file" type="file" style="opacity:0">
<button id="disabled" disabled>disabled button</button>

<div style="position:relative;width:300px;height:40px">
  <button id="covered" style="position:absolute;top:0;left:0">covered button</button>
  <div style="position:absolute;top:0;left:0;width:300px;height:40px;background:#eee;
              z-index:5">cover</div>
</div>

<input id="filled" value="prefilled value">

<iframe id="same" style="border:5px solid #000;width:320px;height:60px"
        srcdoc='<input id="inner" placeholder="same-origin input">'></iframe>
<iframe id="cross" style="border:6px solid #000;width:320px;height:60px" src="__CROSS__/frame"></iframe>
</body></html>"""


# Review regressions: overlays over iframes, styled checkboxes, non-text targets
# for type_text, and animated elements.
EXTRA_PAGE = """<!doctype html><html><body style="margin:0;font:16px sans-serif">
<div id="log"></div>

<label><input id="styled" type="checkbox"
  style="position:absolute;opacity:0;width:20px;height:20px;margin:0">
  <span id="fake" style="display:inline-block;width:20px;height:20px;background:#09f"></span>
  styled checkbox</label>

<div style="display:inline-block;position:relative">
  <input id="standin" type="checkbox" style="opacity:0;width:20px;height:20px;margin:0">
  <span style="position:absolute;inset:0;background:#f90"></span>
</div>

<input id="plain" type="checkbox"> plain checkbox

<button id="mover" onclick="document.getElementById('log').textContent='mover-clicked'"
  style="position:relative;animation:slide 0.8s linear infinite alternate">moving button</button>
<style>@keyframes slide { from { left: 0 } to { left: 120px } }</style>

<div style="position:relative;width:340px;height:80px">
  <iframe id="behind" style="width:320px;height:60px;border:0"
          srcdoc='<button id="hidden-btn">hidden frame button</button>'></iframe>
  <div style="position:absolute;inset:0;background:#ccc;z-index:5">modal over frame</div>
</div>

<div style="position:relative;width:200px;height:40px">
  <input id="buried" type="checkbox" style="opacity:0;width:20px;height:20px;margin:0">
</div>
<div style="position:fixed;left:0;bottom:0;width:100%;height:80px;background:#fee;
            z-index:9">cookie banner</div>
<script>
  // Put the buried checkbox under the fixed banner.
  const b = document.getElementById('buried');
  b.parentElement.style.position = 'fixed';
  b.parentElement.style.left = '0';
  b.parentElement.style.bottom = '20px';
</script>
</body></html>"""


# Stable IDs: a list that grows, re-renders, and scrolls.
STABLE_PAGE = """<!doctype html><html><body style="margin:0;font:16px sans-serif">
<div id="log"></div>
<div id="list">
  <button onclick="document.getElementById('log').textContent='alpha-clicked'">alpha</button>
  <button onclick="document.getElementById('log').textContent='beta-clicked'">beta</button>
  <a href="#g">gamma link</a>
</div>
<div style="height:2000px"></div>
<button id="far">far button</button>
<script>
  // What a framework does on re-render: same markup, brand-new nodes.
  window.rerender = () => { const l = document.getElementById('list');
    l.innerHTML = l.innerHTML; };
  window.prepend = () => document.getElementById('list').insertAdjacentHTML(
    'afterbegin', '<button>inserted</button>');
</script>
</body></html>"""

OTHER_PAGE = """<!doctype html><body><a href="/">home</a>
<button onclick="this.textContent = 'clicked'">other</button></body>"""


@pytest.fixture(scope="module")
def server() -> Iterator[int]:
    pages: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = pages.get(self.path, "").encode()
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    pages["/frame"] = FRAME_PAGE
    pages["/extra"] = EXTRA_PAGE
    pages["/stable"] = STABLE_PAGE
    pages["/other"] = OTHER_PAGE
    pages["/"] = MAIN_PAGE.replace("__CROSS__", f"http://localhost:{port}")
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield port
    httpd.shutdown()


@pytest.fixture
async def manager(tmp_path: Path) -> AsyncIterator[BrowserManager]:
    mgr = BrowserManager()
    with patch("browsercontrol.browser.config.user_data_dir", tmp_path / "profile"):
        await mgr.start()
        try:
            yield mgr
        finally:
            await mgr.stop()


@pytest.fixture
async def tools(manager: BrowserManager) -> AsyncIterator[FastMCP]:
    mcp = FastMCP("test")
    register_interaction_tools(mcp)
    register_form_tools(mcp)
    register_content_tools(mcp)
    register_devtools(mcp)
    register_batch_tools(mcp)
    modules = ("interaction", "forms", "content", "devtools", "batch")
    patches = [patch(f"browsercontrol.tools.{m}.browser", manager) for m in modules]
    for p in patches:
        p.start()
    yield mcp
    for p in patches:
        p.stop()


async def _load(manager: BrowserManager, port: int, path: str = "/") -> dict[int, dict[str, Any]]:
    await manager.page.goto(f"http://127.0.0.1:{port}{path}")
    await manager.page.wait_for_load_state("load")
    _, elem_map = await manager.screenshot_with_som()
    return elem_map


def _find(elem_map: dict[int, dict[str, Any]], text: str) -> int:
    for eid, elem in elem_map.items():
        if text in (elem.get("text") or ""):
            return eid
    raise AssertionError(f"no element with text {text!r} in {elem_map}")


def _texts(elem_map: dict[int, dict[str, Any]]) -> list[str]:
    return [e.get("text") or "" for e in elem_map.values()]


async def _call(mcp: FastMCP, name: str, **kwargs: Any) -> Any:
    tool = await mcp.get_tool(name)
    return await tool.fn(**kwargs)


@pytest.mark.skipif(config.engine != "firefox", reason="exercises Firefox's persistent profile")
async def test_firefox_keeps_profile_state_across_restarts(manager, tools, server, tmp_path):
    await _load(manager, server)
    await manager.page.evaluate("localStorage.setItem('saved', 'yes')")
    with pytest.raises(RuntimeError, match="requires headless Chromium"):
        await _call(tools, "save_pdf")
    with pytest.raises(ValueError, match="requires --browser chromium"):
        await manager.connect_over_cdp("http://localhost:9222")
    assert manager.is_started
    await manager.create_session("mobile", device="iPhone 13")
    await _load(manager, server)
    assert await manager.page.evaluate("localStorage.getItem('saved')") is None
    assert manager.page.viewport_size["width"] == 390
    await manager.stop()

    await manager.start()
    await _load(manager, server)
    assert await manager.page.evaluate("localStorage.getItem('saved')") == "yes"
    assert (tmp_path / "profile-firefox").is_dir()
    assert not (tmp_path / "profile").exists()


async def test_click_reaches_button_inside_shadow_dom(manager, tools, server):
    elem_map = await _load(manager, server)
    result = await _call(tools, "click", element_id=_find(elem_map, "shadow button"))
    assert "Clicked" in result[0]
    assert await manager.page.text_content("#log") == "shadow-clicked"


async def test_type_reaches_input_inside_same_origin_iframe(manager, tools, server):
    elem_map = await _load(manager, server)
    eid = _find(elem_map, "same-origin input")
    await _call(tools, "type_text", element_id=eid, text="hello")
    frame = manager.page.frame_locator("#same")
    assert await frame.locator("#inner").input_value() == "hello"


async def test_cross_origin_iframe_elements_are_listed_and_clickable(manager, tools, server):
    elem_map = await _load(manager, server)
    eid = _find(elem_map, "cross button")
    # The 6px border exceeds the moved-tolerance, so this also guards against
    # resolving through bounding_box(), which ignores borders on cross-origin frames.
    # Box is in main-viewport coordinates: inside the cross-origin iframe's box.
    frame_box = await manager.page.locator("#cross").bounding_box()
    assert frame_box is not None
    assert elem_map[eid]["y"] >= frame_box["y"]
    await _call(tools, "click", element_id=eid)
    frame = manager.page.frame_locator("#cross")
    assert await frame.locator("#xbtn").text_content() == "x-clicked"


async def test_iframe_element_boxes_land_on_the_real_element(manager, server):
    """Hovering just inside both corners of a recorded box must hover that element.

    Uses real mouse events rather than Playwright's bounding_box(), which is itself
    off by the border width for elements inside cross-origin iframes.
    """
    elem_map = await _load(manager, server)
    for frame_id, inner_id, text in (
        ("#same", "#inner", "same-origin input"),
        ("#cross", "#xbtn", "cross button"),
    ):
        elem = elem_map[_find(elem_map, text)]
        frame = await (await manager.page.query_selector(frame_id)).content_frame()
        corners = (
            (elem["x"] + 2, elem["y"] + 2),
            (elem["x"] + elem["width"] - 2, elem["y"] + elem["height"] - 2),
        )
        for x, y in corners:
            await manager.page.mouse.move(x, y)
            hovered = await frame.evaluate(
                f"document.querySelector('{inner_id}').matches(':hover')"
            )
            assert hovered, f"{text}: ({x}, {y}) missed the element"


async def test_cursor_pointer_div_is_collected_once(manager, tools, server):
    elem_map = await _load(manager, server)
    texts = _texts(elem_map)
    card = [t for t in texts if "card title" in t]
    assert len(card) == 1, "card should be listed once, not once per child span"
    assert "card body" not in texts
    await _call(tools, "click", element_id=_find(elem_map, "card title"))
    assert await manager.page.text_content("#log") == "card-clicked"


async def test_hidden_and_covered_elements_are_excluded(manager, server):
    texts = _texts(await _load(manager, server))
    assert "invisible" not in texts
    assert "transparent" not in texts
    assert "covered button" not in texts


async def test_transparent_file_input_is_kept_for_uploads(manager, server):
    elem_map = await _load(manager, server)
    assert any(e["tag"] == "input" and e["type"] == "file" for e in elem_map.values())


async def test_disabled_element_is_flagged(manager, server):
    elem_map = await _load(manager, server)
    assert elem_map[_find(elem_map, "disabled button")]["disabled"] is True
    assert elem_map[_find(elem_map, "shadow button")]["disabled"] is False


async def test_removed_element_is_reported_stale(manager, tools, server):
    elem_map = await _load(manager, server)
    eid = _find(elem_map, "disabled button")
    await manager.page.evaluate("document.getElementById('disabled').remove()")
    with pytest.raises(StaleElementError, match="no longer on the page"):
        await manager.resolve_element(eid)
    result = await _call(tools, "click", element_id=eid)
    assert "stale" in result[0]
    assert "Found" in result[0], "a fresh element summary should accompany the error"


async def test_moved_element_keeps_its_id_and_resolves(manager, server):
    """A layout shift no longer makes the ID stale: the same element is found again."""
    elem_map = await _load(manager, server)
    eid = _find(elem_map, "disabled button")
    await manager.page.evaluate("document.getElementById('disabled').style.marginLeft = '200px'")
    locator = await manager.resolve_element(eid)
    assert await locator.get_attribute("id") == "disabled"
    assert manager.get_element_map()[eid]["id"] == "disabled"


async def test_element_maps_are_per_tab(manager, server):
    elem_map = await _load(manager, server)
    assert elem_map
    await manager.create_tab()
    assert manager.get_element_map() == {}
    with pytest.raises(ElementNotFoundError):
        await manager.resolve_element(1)
    await manager.switch_to_tab(0)
    assert manager.get_element_map() == elem_map


async def test_get_text_reads_live_page(manager, tools, server):
    elem_map = await _load(manager, server)
    filled = next(k for k, e in elem_map.items() if e.get("id") == "filled")
    await manager.page.fill("#filled", "edited value")
    assert await _call(tools, "get_page_content", format="text", element_id=filled) == (
        f"Element {filled} text: edited value"
    )

    long_text = await _call(
        tools, "get_page_content", format="text", element_id=_find(elem_map, "card title")
    )
    assert "card body" in long_text, "full text, not the truncated summary label"


async def test_inspect_element_inside_shadow_dom(manager, tools, server):
    elem_map = await _load(manager, server)
    result = await _call(tools, "inspect_element", element_id=_find(elem_map, "shadow button"))
    assert "Tag: <button>" in result
    assert "ID: #shadow-btn" in result


def _by_id(elem_map: dict[int, dict[str, Any]], dom_id: str) -> int:
    return next(k for k, e in elem_map.items() if e.get("id") == dom_id)


async def test_iframe_behind_a_parent_overlay_is_not_numbered(manager, server):
    elem_map = await _load(manager, server, "/extra")
    assert not any("hidden frame button" in t for t in _texts(elem_map))


async def test_transparent_checkbox_under_an_unrelated_banner_is_not_numbered(manager, server):
    elem_map = await _load(manager, server, "/extra")
    assert not any(e.get("id") == "buried" for e in elem_map.values())


@pytest.mark.parametrize("dom_id", ["styled", "standin", "plain"])
async def test_check_checkbox_sets_state_for_styled_and_plain_inputs(
    manager, tools, server, dom_id
):
    elem_map = await _load(manager, server, "/extra")
    eid = _by_id(elem_map, dom_id)
    result = await _call(tools, "check_checkbox", element_id=eid, check=True)
    assert "checked is now True" in result[0]
    assert await manager.page.is_checked(f"#{dom_id}")
    # Idempotent: checking again leaves it checked rather than toggling it off.
    eid = _by_id(manager.get_element_map(), dom_id)
    await _call(tools, "check_checkbox", element_id=eid, check=True)
    assert await manager.page.is_checked(f"#{dom_id}")


async def test_type_text_refuses_a_checkbox_without_toggling_it(manager, tools, server):
    elem_map = await _load(manager, server, "/extra")
    with pytest.raises(RuntimeError, match="not a text field"):
        await _call(tools, "type_text", element_id=_by_id(elem_map, "plain"), text="yes")
    assert not await manager.page.is_checked("#plain")


async def test_animated_element_can_still_be_resolved(manager, server):
    elem_map = await _load(manager, server, "/extra")
    eid = _find(elem_map, "moving button")
    await manager.page.wait_for_timeout(200)
    await manager.resolve_element(eid)


async def test_disabled_click_reports_immediately(manager, tools, server):
    elem_map = await _load(manager, server)
    result = await _call(tools, "click", element_id=_find(elem_map, "disabled button"))
    assert "is disabled" in result[0]


async def test_marks_are_stripped_from_serialized_html(manager, server):
    await _load(manager, server)
    html = await manager.page.content()
    assert "data-bc-id" in html, "fixture should be tagged, or this test proves nothing"
    assert "data-bc-id" not in strip_marks(html)


# ----- stable IDs ------------------------------------------------------------


def _ids_by_text(elem_map: dict[int, dict[str, Any]]) -> dict[str, int]:
    return {e.get("text") or "": eid for eid, e in elem_map.items()}


async def test_ids_survive_insertions_above(manager, server):
    before = _ids_by_text(await _load(manager, server, "/stable"))
    await manager.page.evaluate("prepend()")
    _, elem_map = await manager.screenshot_with_som()
    after = _ids_by_text(elem_map)
    for text in ("alpha", "beta", "gamma link"):
        assert after[text] == before[text], f"{text} was renumbered"
    assert after["inserted"] == max(before.values()) + 1


async def test_re_rendered_elements_keep_their_ids(manager, server):
    before = _ids_by_text(await _load(manager, server, "/stable"))
    await manager.page.evaluate("rerender()")
    _, elem_map = await manager.screenshot_with_som()
    assert _ids_by_text(elem_map) == before


async def test_scrolling_away_and_back_keeps_ids(manager, server):
    before = _ids_by_text(await _load(manager, server, "/stable"))
    await manager.page.evaluate("window.scrollTo(0, 1800)")
    _, middle = await manager.screenshot_with_som()
    assert "alpha" not in _ids_by_text(middle)
    assert _ids_by_text(middle)["far button"] not in before.values()
    await manager.page.evaluate("window.scrollTo(0, 0)")
    _, elem_map = await manager.screenshot_with_som()
    assert _ids_by_text(elem_map) == before


async def test_new_page_restarts_numbering(manager, server):
    await _load(manager, server, "/stable")
    elem_map = await _load(manager, server, "/other")
    assert sorted(elem_map) == [1, 2]


async def test_batch_refuses_reused_ids_until_the_new_page_is_shown(manager, tools, server):
    old = await _load(manager, server, "/stable")
    steps = [
        {"action": "navigate", "url": f"http://127.0.0.1:{server}/other"},
        {"action": "click", "element_id": _find(old, "beta")},
        {"action": "click", "element_id": _find(old, "beta")},
    ]
    text, _ = await _call(tools, "act", steps=steps, stop_on_error=False)
    assert text.count("is stale") == 2
    assert await manager.page.locator("button").inner_text() == "other"
    new_id = _find(manager.shown_element_map(), "other")
    await _call(tools, "click", element_id=new_id)
    assert await manager.page.locator("button").inner_text() == "clicked"


async def test_id_from_an_older_layout_still_reaches_its_element(manager, tools, server):
    """The page shifted after the screenshot; the same number still clicks the same button."""
    elem_map = await _load(manager, server, "/stable")
    beta = _find(elem_map, "beta")
    await manager.page.evaluate("prepend(); prepend()")
    result = await _call(tools, "click", element_id=beta)
    assert "stale" not in result[0]
    assert await manager.page.text_content("#log") == "beta-clicked"


async def test_re_rendered_element_is_clicked_without_a_new_screenshot(manager, tools, server):
    elem_map = await _load(manager, server, "/stable")
    alpha = _find(elem_map, "alpha")
    await manager.page.evaluate("rerender()")
    await _call(tools, "click", element_id=alpha)
    assert await manager.page.text_content("#log") == "alpha-clicked"


async def test_node_key_is_stripped_from_page_html(manager, server):
    await _load(manager, server, "/stable")
    html = await manager.page.content()
    assert "data-bc-key" in html
    assert "data-bc-key" not in strip_marks(html)
