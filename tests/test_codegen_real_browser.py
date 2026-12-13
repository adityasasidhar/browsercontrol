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
    manager,
    open_app,
    tools,
)
from tests.test_som_real_browser import _browser_available

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(not _browser_available(), reason="selected browser is unavailable"),
]


@pytest.fixture(scope="module")
def server() -> Iterator[int]:
    pages = {"/": APP_PAGE}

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
