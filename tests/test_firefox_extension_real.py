"""End to end in stock Firefox: BrowserControl's tools through the extension.

Starts headless Firefox under geckodriver with the unpacked extension installed,
connects BrowserControl (in process, on a free port), pairs and shares a tab through
the popup the way a user would, then drives the real tools against local fixture
pages, including a cross-origin iframe and an open shadow root.
"""

import asyncio
import base64
import re
import sys
import threading
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import ModuleType
from typing import Any

import pytest
import pytest_asyncio
from fastmcp import Client, FastMCP

import browsercontrol.browser as browser_module
from browsercontrol.browser import BrowserManager
from browsercontrol.config import config
from browsercontrol.resources import SessionBindingMiddleware
from browsercontrol.server import TOOLSET_REGISTRARS
from browsercontrol.tools._firefox_mode import FirefoxModeMiddleware
from browsercontrol.tools._summary import ImageOmissionMiddleware
from tests.firefox_harness import Firefox, firefox_available, free_port, wait_for
from tests.test_som_real_browser import FRAME_PAGE, MAIN_PAGE, OTHER_PAGE, STABLE_PAGE

pytestmark = [
    pytest.mark.firefox_extension,
    pytest.mark.skipif(not firefox_available(), reason="Firefox or geckodriver is missing"),
    pytest.mark.asyncio(loop_scope="module"),
]

# Inputs a framework owns, a contenteditable editor, a dropdown, a checkbox, a link
# that opens a tab, and a button that shows an alert.
FIREFOX_PAGE = """<!doctype html><html><body style="margin:0;font:16px sans-serif">
<div id="log">ready</div>
<input id="react" placeholder="react input">
<div id="state"></div>
<div id="ce" contenteditable="true" aria-label="editor"
     style="width:300px;min-height:24px;border:1px solid #999">old text</div>
<select id="fruit" aria-label="fruit"><option value="a">Apple</option>
  <option value="b">Banana</option></select>
<label><input id="agree" type="checkbox"> agree to terms</label>
<a id="blank" href="/other" target="_blank">open other</a>
<button id="alert" onclick="alert('hello')">alert button</button>
<script>
  // React's value tracker: assignments through the element's own value property
  // are remembered, and an input event whose value matches is ignored. Only a
  // value set through the prototype's setter reaches the "state".
  const inp = document.getElementById('react');
  const desc = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
  let tracked = inp.value;
  Object.defineProperty(inp, 'value', {configurable: true,
    get() { return desc.get.call(this); },
    set(v) { tracked = '' + v; desc.set.call(this, v); }});
  inp.addEventListener('input', () => {
    const now = desc.get.call(inp);
    if (now !== tracked) { tracked = now; document.getElementById('state').textContent = now; }
  });
  const log = (text) => { document.getElementById('log').textContent = text; };
  document.getElementById('ce').addEventListener('input', () => log('ce-input'));
  document.getElementById('fruit').addEventListener('change', e => log('fruit:' + e.target.value));
  document.getElementById('agree').addEventListener('change', e => log('agree:' + e.target.checked));
</script>
</body></html>"""

# A form whose default button carries a value, a read-only field, and a text box
# widget that can't take focus next to a real field.
FORMS_PAGE = """<!doctype html><html><body style="margin:0;font:16px sans-serif">
<div id="log">ready</div>
<form id="f">
  <input id="q" placeholder="query field">
  <button name="intent" value="save">Save</button>
</form>
<input id="ro" readonly value="fixed" placeholder="readonly field">
<input id="other" placeholder="other field">
<div id="fake" role="textbox" style="width:200px;border:1px solid #999">fake box</div>
<script>
  document.getElementById('f').addEventListener('submit', e => {
    e.preventDefault();
    document.getElementById('log').textContent =
      'submitter:' + (e.submitter ? e.submitter.value : 'none');
  });
</script>
</body></html>"""

# Text that wait_for must see although it has no box of its own: a button input's
# value, and text inside display: contents.
WAITS_PAGE = """<!doctype html><html><body style="margin:0;font:16px sans-serif">
<input type="submit" value="Send it">
<p>Status: <span style="display:contents">Saved ok</span></p>
</body></html>"""


@pytest.fixture(scope="module")
def site() -> Iterator[str]:
    pages: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = pages.get(self.path.split("#")[0], "").encode()
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    pages.update(
        {
            "/": MAIN_PAGE.replace("__CROSS__", f"http://localhost:{port}"),
            "/frame": FRAME_PAGE,
            "/stable": STABLE_PAGE,
            "/other": OTHER_PAGE,
            "/firefox": FIREFOX_PAGE,
            "/forms": FORMS_PAGE,
            "/waits": WAITS_PAGE,
        }
    )
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    httpd.shutdown()


@dataclass
class Attached:
    firefox: Firefox
    manager: BrowserManager
    mcp: FastMCP
    site: str
    connect_text: str


def _tool_modules() -> list[ModuleType]:
    """Every BrowserControl module holding the global manager, which tools act through."""
    return [
        module
        for name, module in list(sys.modules.items())
        if name.startswith("browsercontrol.")
        and name != "browsercontrol.browser"
        and getattr(module, "browser", None) is browser_module.browser
    ]


def _server() -> FastMCP:
    mcp = FastMCP("firefox-e2e")
    mcp.add_middleware(FirefoxModeMiddleware())
    mcp.add_middleware(SessionBindingMiddleware())
    mcp.add_middleware(ImageOmissionMiddleware())
    for registrars in TOOLSET_REGISTRARS.values():
        for register in registrars:
            register(mcp)
    return mcp


async def call(h: Attached, name: str, **args: Any) -> tuple[str, bytes | None, bool]:
    """Call a tool the way an MCP client does: (text, image bytes, is_error)."""
    async with Client(h.mcp) as client:
        result = await client.call_tool(name, args, raise_on_error=False)
    text = "\n".join(c.text for c in result.content if c.type == "text")
    image = next((base64.b64decode(c.data) for c in result.content if c.type == "image"), None)
    return text, image, result.is_error


def element_id(h: Attached, text: str) -> int:
    """The ID the agent was last shown for the element whose label contains ``text``."""
    for eid, elem in h.manager.get_element_map().items():
        if text in (elem.get("text") or ""):
            return eid
    raise AssertionError(f"no element {text!r} in {h.manager.get_element_map()}")


async def wd(func: Any, *args: Any) -> Any:
    """Run a blocking WebDriver call off the event loop, which serves the extension."""
    return await asyncio.to_thread(func, *args)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def ff(site: str, tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[Attached]:
    firefox = await wd(Firefox)
    manager = BrowserManager()
    port = free_port()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "firefox_port", port)
        mp.setattr(config, "firefox_pairing_file", tmp_path_factory.mktemp("ff") / "pairing.json")
        for module in _tool_modules():
            mp.setattr(module, "browser", manager)
        mcp = _server()
        h = Attached(firefox, manager, mcp, site, "")
        try:
            await wd(firefox.navigate, f"{site}/firefox")
            h.connect_text, _, _ = await call(h, "connect", browser="firefox")
            match = re.search(r"Pairing code: (\d{3}-\d{3})", h.connect_text)
            assert match, h.connect_text
            # Typed as the agent shows it, with the hyphen.
            await wd(firefox.share_tab, match.group(1), port)
            await asyncio.to_thread(
                wait_for,
                lambda: manager.firefox and manager.sync_firefox(manager.firefox).has_tab,
                10,
                "BrowserControl to see the shared tab",
            )
            yield h
        finally:
            await manager.disconnect_firefox()
            await wd(firefox.quit)


async def open_page(h: Attached, path: str) -> str:
    text, image, is_error = await call(h, "navigate", url=f"{h.site}{path}")
    assert not is_error, text
    assert image, text
    return text


async def test_connect_pair_and_share(ff: Attached) -> None:
    assert "Pairing code" in ff.connect_text
    text, image, is_error = await call(ff, "screenshot")
    assert not is_error, text
    image_headers = (b"RIFF", b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xdb")  # webp/png/jpeg
    assert image and image[:4] in image_headers, text
    assert ff.manager.get_element_map(), text
    # Connecting again while a tab is shared attaches straight away.
    text, image, _ = await call(ff, "connect", browser="firefox")
    assert text.startswith("Attached to Firefox tab"), text
    assert image


async def test_ids_are_stable_and_click_follows_link(ff: Attached) -> None:
    await open_page(ff, "/stable")
    alpha = element_id(ff, "alpha")
    await wd(ff.firefox.execute, "window.rerender()")
    await call(ff, "screenshot")
    assert element_id(ff, "alpha") == alpha
    text, _, is_error = await call(ff, "click", element_id=alpha)
    assert not is_error, text
    assert await wd(ff.firefox.text, "#log") == "alpha-clicked"
    text, _, _ = await call(ff, "click", element_id=element_id(ff, "gamma link"))
    assert (await wd(lambda: ff.firefox.url)).endswith("#g"), text

    await open_page(ff, "/other")
    text, _, is_error = await call(ff, "click", element_id=element_id(ff, "home"))
    assert not is_error, text
    await asyncio.to_thread(wait_for, lambda: ff.firefox.url == f"{ff.site}/", 10, "the link")


async def test_type_into_react_controlled_input(ff: Attached) -> None:
    await open_page(ff, "/firefox")
    text, _, is_error = await call(
        ff, "type_text", element_id=element_id(ff, "react input"), text="hello"
    )
    assert not is_error, text
    assert await wd(ff.firefox.text, "#state") == "hello"


async def test_contenteditable_typing(ff: Attached) -> None:
    await open_page(ff, "/firefox")
    text, _, is_error = await call(
        ff, "type_text", element_id=element_id(ff, "editor"), text="new text"
    )
    assert not is_error, text
    assert await wd(ff.firefox.text, "#ce") == "new text"
    assert await wd(ff.firefox.text, "#log") == "ce-input"


async def test_select_and_checkbox(ff: Attached) -> None:
    await open_page(ff, "/firefox")
    text, _, is_error = await call(
        ff, "select_option", element_id=element_id(ff, "fruit"), option="Banana"
    )
    assert not is_error, text
    assert "Banana" in text
    assert await wd(ff.firefox.text, "#log") == "fruit:b"
    text, _, is_error = await call(ff, "check_checkbox", element_id=element_id(ff, "agree"))
    assert not is_error, text
    assert await wd(ff.firefox.execute, "return document.getElementById('agree').checked")
    assert await wd(ff.firefox.text, "#log") == "agree:true"


async def test_enter_submits_through_the_default_button(ff: Attached) -> None:
    await open_page(ff, "/forms")
    text, _, is_error = await call(
        ff, "type_text", element_id=element_id(ff, "query field"), text="cats"
    )
    assert not is_error, text
    text, _, is_error = await call(ff, "press_key", key="Enter")
    assert not is_error, text
    assert await wd(ff.firefox.text, "#log") == "submitter:save"


async def test_readonly_field_is_not_typed_into(ff: Attached) -> None:
    await open_page(ff, "/forms")
    text, _, is_error = await call(
        ff, "type_text", element_id=element_id(ff, "readonly field"), text="changed"
    )
    assert is_error and "read-only" in text, text
    assert await wd(ff.firefox.execute, "return document.getElementById('ro').value") == "fixed"


async def test_typing_never_lands_in_another_field(ff: Attached) -> None:
    await open_page(ff, "/forms")
    text, _, is_error = await call(
        ff, "type_text", element_id=element_id(ff, "other field"), text="keep"
    )
    assert not is_error, text
    text, _, is_error = await call(
        ff, "type_text", element_id=element_id(ff, "fake box"), text="lost"
    )
    assert is_error and "did not focus a text field" in text, text
    assert await wd(ff.firefox.execute, "return document.getElementById('other').value") == "keep"


async def test_cross_origin_iframe_click(ff: Attached) -> None:
    await open_page(ff, "/")
    text, _, is_error = await call(ff, "click", element_id=element_id(ff, "cross button"))
    assert not is_error, text
    await call(ff, "screenshot")
    assert element_id(ff, "x-clicked")


async def test_shadow_dom_click(ff: Attached) -> None:
    await open_page(ff, "/")
    text, _, is_error = await call(ff, "click", element_id=element_id(ff, "shadow button"))
    assert not is_error, text
    assert await wd(ff.firefox.text, "#log") == "shadow-clicked"


async def test_wait_for_text_selector_and_network(ff: Attached) -> None:
    await open_page(ff, "/firefox")
    await wd(
        ff.firefox.execute,
        "setTimeout(() => { const d = document.createElement('div'); d.id = 'late';"
        " d.textContent = 'Arrived   LATE'; document.body.append(d); }, 400)",
    )
    text, image, is_error = await call(ff, "wait_for", text="arrived late", timeout_seconds=5)
    assert not is_error and image, text
    assert text.startswith("Done waiting for text 'arrived late' to be visible"), text
    text, _, _ = await call(ff, "wait_for", selector="#late", state="attached")
    assert text.startswith("Done waiting for selector '#late' to be attached"), text
    await wd(
        ff.firefox.execute,
        "setTimeout(() => { document.getElementById('late').style.display = 'none'; }, 300)",
    )
    text, _, _ = await call(ff, "wait_for", selector="#late", state="hidden", timeout_seconds=5)
    assert text.startswith("Done waiting for selector '#late' to be hidden"), text
    text, _, is_error = await call(ff, "wait_for", text="never shown", timeout_seconds=0.5)
    assert not is_error, text
    assert text.startswith("Timed out after 0.5s waiting for text 'never shown'"), text
    text, _, is_error = await call(ff, "wait_for", selector="[[")
    assert is_error and "not a valid CSS selector" in text, text
    text, _, is_error = await call(ff, "wait_for", network_idle=True)
    assert not is_error and text.startswith("Done waiting for network idle"), text
    text, _, is_error = await call(ff, "wait_for")
    assert not is_error and text.startswith("Done waiting for the page to settle"), text
    text, image, is_error = await call(ff, "wait_for", seconds=0.2)
    assert not is_error and image and text.startswith("Waited 0.2s"), text


async def test_wait_for_text_in_frames_and_shadow_roots(ff: Attached) -> None:
    await open_page(ff, "/")
    for words in ("cross button", "shadow button"):
        text, _, is_error = await call(ff, "wait_for", text=words, timeout_seconds=5)
        assert not is_error and text.startswith("Done waiting"), text


async def test_wait_for_button_values_and_display_contents(ff: Attached) -> None:
    await open_page(ff, "/waits")
    for words in ("Send it", "Saved ok"):
        text, _, is_error = await call(ff, "wait_for", text=words, timeout_seconds=3)
        assert not is_error and text.startswith("Done waiting"), text


async def test_act_batches_steps_with_one_screenshot(ff: Attached) -> None:
    await open_page(ff, "/firefox")
    steps = [
        {"action": "type", "element_id": element_id(ff, "react input"), "text": "batch"},
        {"action": "select", "element_id": element_id(ff, "fruit"), "option": "Banana"},
        {"action": "check", "element_id": element_id(ff, "agree")},
        {"action": "wait_for", "text": "agree:true", "timeout_seconds": 5},
        {"action": "hover", "element_id": element_id(ff, "alert button")},
    ]
    text, image, is_error = await call(ff, "act", steps=steps, stop_on_error=False)
    assert not is_error and image, text
    assert text.startswith("Ran 5 of 5 step(s), 1 failed:"), text
    assert "5. FAILED (hover): 'hover' steps are not available while attached to Firefox" in text
    assert await wd(ff.firefox.text, "#state") == "batch"
    assert await wd(ff.firefox.execute, "return document.getElementById('fruit').value") == "b"
    assert await wd(ff.firefox.execute, "return document.getElementById('agree').checked")

    await open_page(ff, "/forms")
    steps = [
        {"action": "type", "element_id": element_id(ff, "query field"), "text": "cats"},
        {"action": "press", "key": "Enter"},
        {"action": "wait_for", "text": "submitter:save", "timeout_seconds": 5},
        {"action": "navigate", "url": f"{ff.site}/other"},
    ]
    text, image, is_error = await call(ff, "act", steps=steps)
    assert not is_error and image, text
    assert text.startswith("Ran 4 of 4 step(s), 0 failed:"), text
    assert (await wd(lambda: ff.firefox.url)) == f"{ff.site}/other"


async def test_link_with_target_blank_becomes_agent_tab(ff: Attached) -> None:
    await open_page(ff, "/firefox")
    before = await wd(lambda: ff.firefox.handles)
    text, _, is_error = await call(ff, "click", element_id=element_id(ff, "open other"))
    assert not is_error, text
    await asyncio.to_thread(
        wait_for, lambda: len(ff.firefox.handles) > len(before), 10, "the new tab"
    )
    text, _, _ = await call(ff, "tabs")
    assert "/other" in text, text
    assert text.count(ff.site) >= 2, text
    # Close it, leaving the original tab for the next test.
    index = next(i for i, line in enumerate(_tab_lines(text)) if "/other" in line)
    text, _, is_error = await call(ff, "tabs", action="close", index=index)
    assert not is_error, text


def _tab_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if re.match(r"\s*\*?\s*\[\d+\]", line)]


async def test_restricted_page_message(ff: Attached) -> None:
    await wd(ff.firefox.navigate, "about:robots")
    try:
        text, _, _ = await call(ff, "screenshot")
        assert "can't see this page in Firefox (about:robots)" in text, text
    finally:
        await wd(ff.firefox.navigate, f"{ff.site}/firefox")


async def test_alert_times_out_with_dialog_hint(ff: Attached, monkeypatch: Any) -> None:
    await open_page(ff, "/firefox")
    assert ff.manager.firefox is not None
    monkeypatch.setattr(ff.manager.firefox.bridge, "_timeout", 2.0)
    try:
        text, _, _ = await call(ff, "click", element_id=element_id(ff, "alert button"))
        assert "did not answer within" in text, text
        assert "dialog" in text, text
    finally:
        await wd(ff.firefox.dismiss_alert)


async def test_unlisted_tool_is_refused(ff: Attached) -> None:
    text, _, is_error = await call(ff, "get_console_logs")
    assert is_error
    assert "get_console_logs is not available while attached to Firefox" in text, text


async def test_capture_when_tab_not_in_front(ff: Attached) -> None:
    await open_page(ff, "/firefox")
    shared = await wd(lambda: ff.firefox.handle)
    await wd(ff.firefox.new_tab)
    try:
        text, image, is_error = await call(ff, "screenshot")
        assert not is_error, text
        assert image, text
        assert element_id(ff, "alert button")
    finally:
        await wd(ff.firefox.close_tab)
        await wd(ff.firefox.switch_to, shared)


async def test_reconnects_with_the_stored_pairing(ff: Attached) -> None:
    """Detach, then connect again: the extension proves the pairing, no code needed."""
    text, _, is_error = await call(ff, "connect", disconnect=True)
    assert not is_error and "Detached from Firefox" in text, text
    text, _, is_error = await call(ff, "connect", browser="firefox")
    assert not is_error, text
    assert "Pairing code" not in text, text
    await asyncio.to_thread(
        wait_for,
        lambda: ff.manager.firefox and ff.manager.sync_firefox(ff.manager.firefox).has_tab,
        15,
        "the extension to reconnect",
    )
    text, image, is_error = await call(ff, "screenshot")
    assert not is_error and image, text
