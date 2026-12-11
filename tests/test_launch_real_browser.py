"""Launch settings that only a real browser can confirm, on Chromium or Firefox.

Skips when no browser is available, like test_som_real_browser.py.
"""

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from browsercontrol.browser import BrowserManager
from tests.test_som_real_browser import _browser_available

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(not _browser_available(), reason="selected browser is unavailable"),
]


@pytest.fixture
def local_server() -> Iterator[int]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<p id='ok'>LOCALOK</p>")

        def log_message(self, format: str, *args: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()


async def test_loopback_bypasses_the_system_proxy(
    local_server: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A system proxy (here a dead one) must not stand between the agent and a local dev server.

    Playwright's Firefox profile proxies loopback by default, so without the launch override
    Firefox fails with NS_ERROR_PROXY_CONNECTION_REFUSED while Chromium loads the page.
    """
    dead_proxy = "http://127.0.0.1:9"
    for name in ("http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.setenv(name, dead_proxy)
        monkeypatch.setenv(name.upper(), dead_proxy)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)

    manager = BrowserManager()
    with patch("browsercontrol.browser.config.user_data_dir", tmp_path / "profile"):
        await manager.start()
        try:
            for host in ("127.0.0.1", "localhost"):
                await manager.page.goto(f"http://{host}:{local_server}/", timeout=10_000)
                assert await manager.page.locator("#ok").inner_text() == "LOCALOK", host
        finally:
            await manager.stop()
