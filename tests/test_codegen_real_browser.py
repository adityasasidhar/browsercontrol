"""Generated tests replayed in a separate Playwright process, against real pages.

export_test turns the agent's session into a Playwright test, and a wrong line
only shows when that test runs. So these tests drive the tools against local
pages, export the session, run the generated test with a fresh browser, and
check that it reproduces what the agent saw. Skips when no browser is
available, like test_som_real_browser.py.
"""

import asyncio
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastmcp import FastMCP

from browsercontrol.browser import BrowserManager

# manager and tools are fixtures: pytest finds them by name in this module.
from tests.test_features_real_browser import (
    APP_PAGE,
    call,
    element_id,
    log_text,
    manager,
    open_app,
    tools,
)
from tests.test_som_real_browser import _browser_available

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(not _browser_available(), reason="selected browser is unavailable"),
]


# Every control appends to #log, so the replay must reproduce the whole sequence.
FORM_PAGE = """<!doctype html><html><body style="margin:0;font:16px sans-serif">
<div id="log"></div>
<label for="color">Color</label>
<select id="color"><option value="r">Red</option><option value="g">Green</option></select>
<label><input type="checkbox" id="agree"> Agree</label>
<input id="q" placeholder="Search">
<input id="area" aria-label="Phone" placeholder="Area code">
<input aria-label="Phone" placeholder="Number">
<button data-testid="save-btn">Save</button>
<button id="dbl">Twice</button>
<button id="ctx">Menu</button>
<button id="ask">Ask</button>
<button id="load">Load</button>
<input type="file" id="file" aria-label="Attachment">
<div id="src" tabindex="0" draggable="true" style="width:80px;height:30px;background:#9cf">drag me</div>
<div id="dst" tabindex="0" style="width:120px;height:40px;background:#fc9">drop here</div>
<button id="hov" style="margin-top:40px">Hover me</button>
<script>
  const $ = id => document.getElementById(id);
  const add = s => { const log = $('log'); log.textContent += (log.textContent ? ', ' : '') + s; };
  $('color').onchange = e => add('color ' + e.target.value);
  $('agree').onchange = e => add('agree ' + e.target.checked);
  $('q').onkeydown = e => { if (e.key === 'Enter') add('search ' + e.target.value); };
  $('area').oninput = e => add('area ' + e.target.value);
  document.querySelector('[data-testid=save-btn]').onclick = () => add('saved');
  $('dbl').ondblclick = () => add('double');
  $('ctx').oncontextmenu = e => { e.preventDefault(); add('menu'); };
  $('ask').onclick = () => add(confirm('Sure?') ? 'confirmed' : 'cancelled');
  $('load').onclick = () => fetch('/api/data')
    .then(r => r.json().then(d => add(`value ${d.value} ${r.headers.get('x-mocked')}`)))
    .catch(() => add('load failed'));
  $('file').onchange = e => add('file ' + e.target.files[0].name);
  $('src').addEventListener('dragstart', e => e.dataTransfer.setData('text', 'x'));
  $('dst').addEventListener('dragover', e => e.preventDefault());
  $('dst').addEventListener('drop', e => { e.preventDefault(); add('dropped'); });
  $('hov').onmouseenter = () => add('hovered');
</script>
</body></html>"""


@pytest.fixture(scope="module")
def server() -> Iterator[int]:
    pages = {"/": APP_PAGE, "/form": FORM_PAGE, "/other": "<p>other</p>"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/api/data":
                body, ctype = b'{"value": 42}', "application/json"
            else:
                body, ctype = pages.get(self.path, "").encode(), "text/html"
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1]
    httpd.shutdown()


async def replay(path: Path, test_name: str, engine: str, tmp_path: Path) -> str:
    """Run a generated Python test in a separate Playwright process; return its stdout.

    The stdout ends with ``LOG=`` and the page's ``#log`` text after the test ran.
    """
    runner = tmp_path / "run_generated.py"
    runner.write_text(
        "import importlib.util, os, sys\n"
        "from playwright.sync_api import sync_playwright\n"
        "spec = importlib.util.spec_from_file_location('gen', sys.argv[1])\n"
        "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)\n"
        "os.environ['BC_SECRET_1'] = 'x'\n"
        "with sync_playwright() as pw:\n"
        "    if sys.argv[2] == 'firefox':\n"
        "        b = pw.firefox.launch()\n"
        "    else:\n"
        "        try:\n"
        "            b = pw.chromium.launch(channel='chromium')\n"
        "        except Exception:\n"
        "            b = pw.chromium.launch(channel='chrome')\n"
        "    page = b.new_page()\n"
        "    getattr(mod, sys.argv[3])(page)\n"
        "    print('LOG=' + page.locator('#log').inner_text())\n"
        "    b.close()\n"
    )
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, str(runner), str(path), engine, test_name],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


async def test_exported_test_replays_in_playwright(
    tools: FastMCP, manager: BrowserManager, server: int, tmp_path: Path
) -> None:
    summary = await open_app(tools, server)
    await call(tools, "type_text", element_id=element_id(summary, "input[text]"), text="Ada")
    await call(tools, "type_text", element_id=element_id(summary, "password"), text="s3cret")
    await call(tools, "handle_dialog", accept=True)
    await call(tools, "click", element_id=element_id(summary, "Greet"))
    await call(tools, "wait_for", text="hello Ada")

    output = await call(tools, "export_test", name="greet flow")
    path = tmp_path / "gen" / "test_greet_flow.py"
    code = path.read_text()
    assert "s3cret" not in code and 'os.environ["BC_SECRET_1"]' in code
    assert 'get_by_role("textbox", name="Name", exact=True).fill("Ada")' in code
    assert 'page.once("dialog", lambda dialog: dialog.accept())' in code
    assert 'get_by_role("button", name="Greet", exact=True).click()' in code
    assert str(path) in output

    ts = await call(tools, "export_test", name="greet flow", language="typescript")
    assert 'getByRole("button", { name: "Greet", exact: true }).click();' in ts

    assert "LOG=hello Ada" in await replay(path, "test_greet_flow", manager.engine, tmp_path)


async def test_every_step_kind_replays_in_playwright(
    tools: FastMCP, manager: BrowserManager, server: int, tmp_path: Path
) -> None:
    base = f"http://127.0.0.1:{server}"
    await call(tools, "navigate", url=f"{base}/form")
    await call(tools, "navigate", url=f"{base}/other")
    await call(tools, "navigate", url="back")
    summary, _ = await call(tools, "navigate", url="reload")
    # Globs as the agent writes them: url_matches reads them with fnmatch, so "*"
    # crosses "/" here, which Playwright's own globs and to_have_url strings do not.
    assert (await call(tools, "verify", url="*/form")).startswith("PASS")
    await call(
        tools,
        "mock_route",
        url_pattern="*/api/data",
        body='{"value": 7}',
        headers={"X-Mocked": "1"},
    )

    def eid(text: str) -> int:
        return element_id(summary, text)

    # The first "Phone" field in the summary is the one with the "Area code" placeholder.
    upload = tmp_path / "note.txt"
    upload.write_text("hi")
    await call(tools, "select_option", element_id=eid("select-one"), option="Green")
    await call(tools, "check_checkbox", element_id=eid("Agree"), check=True)
    await call(tools, "type_text", element_id=eid("Search"), text="Ada")
    await call(tools, "press_key", key="Enter")
    await call(tools, "type_text", element_id=eid("Phone"), text="555")
    await call(tools, "click", element_id=eid("Save"))
    await call(tools, "click", element_id=eid("Twice"), count=2)
    await call(tools, "click", element_id=eid("Menu"), button="right")
    await call(tools, "handle_dialog", accept=False)
    await call(tools, "click", element_id=eid("Ask"))
    await call(tools, "click", element_id=eid("Load"))
    await call(tools, "wait_for", text="value 7 1")
    await call(tools, "upload_file", element_id=eid("Attachment"), file_path=str(upload))
    await call(tools, "drag", source_id=eid("drag me"), target_id=eid("drop here"))
    await call(tools, "hover", element_id=eid("Hover me"))
    await call(tools, "scroll", direction="down", amount="small")
    await call(tools, "wait_for", seconds=0.1)
    assert (await call(tools, "verify", text="dropped")).startswith("PASS")
    assert (await call(tools, "verify", element_id=eid("Search"), value="Ada")).startswith("PASS")
    assert (await call(tools, "verify", element_id=eid("Twice"), text="Twice")).startswith("PASS")

    agent_log = await log_text(manager)
    assert agent_log == (
        "color g, agree true, search Ada, area 555, saved, double, menu, cancelled, "
        "value 7 1, file note.txt, dropped, hovered"
    )
    await call(tools, "export_test", name="every step")
    path = tmp_path / "gen" / "test_every_step.py"
    code = path.read_text()
    # The real page chose these candidates: a test id, and a placeholder where the
    # role and the label are shared by two fields.
    assert 'page.get_by_test_id("save-btn").click()' in code
    assert 'page.get_by_placeholder("Area code", exact=True).fill("555")' in code
    assert "not replayable" not in code and "not supported" not in code

    # A fresh browser against the same server reproduces the same event sequence.
    assert f"LOG={agent_log}\n" in await replay(path, "test_every_step", manager.engine, tmp_path)
