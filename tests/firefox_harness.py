"""Drive stock Firefox with the BrowserControl extension through geckodriver (stdlib only).

The real-Firefox suite (``test_firefox_extension_real.py``) uses this to start headless
Firefox, install the unpacked add-on temporarily, and share a tab the way a user
would: open the popup, enter the pairing code the agent was given, choose Share.
"""

from __future__ import annotations

import base64
import io
import json
import shutil
import socket
import subprocess  # nosec B404 - starts geckodriver, a fixed local binary
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar
from urllib.parse import quote

if TYPE_CHECKING:
    from collections.abc import Callable

ADDON_DIR = Path(__file__).resolve().parent.parent / "extension" / "firefox" / "addon"
ADDON_ID: str = json.loads((ADDON_DIR / "manifest.json").read_text())["browser_specific_settings"][
    "gecko"
]["id"]
# Pinned through extensions.webextensions.uuids, so the popup's URL is known.
ADDON_UUID = "6f1c3c2e-5b0a-4d7e-9a43-0b6c1d2e3f40"
ELEMENT_KEY = "element-6066-11e4-a52e-4f735466cecf"

T = TypeVar("T")


def firefox_available() -> bool:
    """True when both Firefox and geckodriver are on PATH."""
    return shutil.which("firefox") is not None and shutil.which("geckodriver") is not None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


def addon_zip_base64() -> str:
    """The add-on directory zipped, as geckodriver's install endpoint wants it."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ADDON_DIR.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(ADDON_DIR).as_posix())
    return base64.b64encode(buf.getvalue()).decode()


def wait_for(predicate: Callable[[], T], timeout: float = 10.0, what: str = "condition") -> T:
    """Poll ``predicate`` until it returns something truthy."""
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except WebDriverError as e:
            last_error = e
        time.sleep(0.1)
    raise TimeoutError(f"Timed out waiting for {what}" + (f": {last_error}" if last_error else ""))


class WebDriverError(RuntimeError):
    """A WebDriver command failed."""

    def __init__(self, error: str, message: str) -> None:
        super().__init__(f"{error}: {message}")
        self.error = error


class Firefox:
    """Headless Firefox under geckodriver, with the extension installed."""

    def __init__(self) -> None:
        geckodriver = shutil.which("geckodriver")
        if geckodriver is None:
            raise RuntimeError("geckodriver is not on PATH")
        self.port = free_port()
        self._proc = subprocess.Popen(  # nosec B603 - fixed arguments, no shell
            # System access lets the harness open the popup page in a tab (below).
            [geckodriver, "--port", str(self.port), "--host", "127.0.0.1", "--allow-system-access"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_for(self._ready, timeout=20, what="geckodriver")
            prefs = {
                "extensions.webextensions.uuids": json.dumps({ADDON_ID: ADDON_UUID}),
                # geckodriver turns the popup blocker off; users have it on.
                "dom.disable_open_during_load": True,
            }
            capabilities = {
                "browserName": "firefox",
                "moz:firefoxOptions": {
                    "args": ["-headless"],
                    "prefs": prefs,
                },
                "unhandledPromptBehavior": "ignore",
            }
            result = self._call("POST", "/session", {"capabilities": {"alwaysMatch": capabilities}})
            self.session_id: str = result["sessionId"]
            self.call(
                "POST", "/moz/addon/install", {"addon": addon_zip_base64(), "temporary": True}
            )
        except BaseException:
            self._proc.terminate()
            raise

    # ----- transport ------------------------------------------------------

    def _ready(self) -> bool:
        try:
            return bool(self._call("GET", "/status").get("ready"))
        except (OSError, WebDriverError):
            return False

    def _call(self, method: str, path: str, body: Any = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # nosec B310
                return json.loads(response.read())["value"]
        except urllib.error.HTTPError as e:
            value = json.loads(e.read() or b"{}").get("value", {})
            raise WebDriverError(
                value.get("error", str(e.code)), value.get("message", "")
            ) from None

    def call(self, method: str, path: str, body: Any = None) -> Any:
        return self._call(method, f"/session/{self.session_id}{path}", body)

    def quit(self) -> None:
        try:
            self._call("DELETE", f"/session/{self.session_id}")
        except (OSError, WebDriverError):
            pass
        finally:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    # ----- windows and pages ------------------------------------------------

    def navigate(self, url: str) -> None:
        self.call("POST", "/url", {"url": url})

    @property
    def url(self) -> str:
        return str(self.call("GET", "/url"))

    @property
    def handle(self) -> str:
        return str(self.call("GET", "/window"))

    @property
    def handles(self) -> list[str]:
        return list(self.call("GET", "/window/handles"))

    def switch_to(self, handle: str) -> None:
        self.call("POST", "/window", {"handle": handle})

    def new_tab(self) -> str:
        """Open a tab in front of the current one and switch to it."""
        handle = str(self.call("POST", "/window/new", {"type": "tab"})["handle"])
        self.switch_to(handle)
        return handle

    def close_tab(self) -> None:
        self.call("DELETE", "/window")

    def execute(self, script: str, *args: Any) -> Any:
        return self.call("POST", "/execute/sync", {"script": script, "args": list(args)})

    def dismiss_alert(self) -> None:
        try:
            self.call("POST", "/alert/dismiss", {})
        except WebDriverError as e:
            if e.error != "no such alert":
                raise

    # ----- elements ---------------------------------------------------------

    def find(self, css: str) -> str:
        found = self.call("POST", "/element", {"using": "css selector", "value": css})
        return str(found[ELEMENT_KEY])

    def click(self, css: str) -> None:
        self.call("POST", f"/element/{self.find(css)}/click", {})

    def type(self, css: str, text: str) -> None:
        self.call("POST", f"/element/{self.find(css)}/value", {"text": text})

    def text(self, css: str) -> str:
        return str(self.call("GET", f"/element/{self.find(css)}/text"))

    # ----- the extension -----------------------------------------------------

    def popup_url(self, tab_url: str) -> str:
        return f"moz-extension://{ADDON_UUID}/popup/popup.html?tabUrl={quote(tab_url, safe='')}"

    def open_extension_page(self, url: str) -> str:
        """Open a moz-extension:// page in a new tab and switch to it.

        WebDriver refuses to navigate content to extension pages, so the tab is opened
        from the browser's own (chrome) context, as a click in the toolbar would.
        """
        before = set(self.handles)
        self.call("POST", "/moz/context", {"context": "chrome"})
        try:
            self.execute(
                "const principal = Services.scriptSecurityManager.getSystemPrincipal();"
                "gBrowser.selectedTab = gBrowser.addTab(arguments[0], "
                "{triggeringPrincipal: principal});",
                url,
            )
        finally:
            self.call("POST", "/moz/context", {"context": "content"})
        handle = wait_for(lambda: next(iter(set(self.handles) - before), None), what="the tab")
        self.switch_to(handle)
        return handle

    def share_tab(self, code: str | None, port: int) -> None:
        """Share the current tab through the popup: set the port, pair, choose Share."""
        tab_handle, tab_url = self.handle, self.url
        self.open_extension_page(self.popup_url(tab_url))
        try:
            wait_for(lambda: self.find("#buttons button"), what="the popup")
            self.execute(
                "document.getElementById('port').value = arguments[0];"
                "document.getElementById('port-form').requestSubmit();",
                str(port),
            )
            if code is not None:
                wait_for(lambda: self.find("#btn-pair"), what="the pairing form")
                self.type("#code", code)
                self.click("#btn-pair")
            try:
                wait_for(lambda: self.find("#btn-share"), timeout=15, what="the Share button")
            except TimeoutError as e:
                raise TimeoutError(f"{e} (the popup says: {self.text('#message')!r})") from None
            self.click("#btn-share")
            wait_for(
                lambda: self.text("#title") == "Shared with BrowserControl",
                timeout=15,
                what="the tab to be shared",
            )
        finally:
            self.close_tab()
            self.switch_to(tab_handle)
