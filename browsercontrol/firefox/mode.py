"""Firefox mode of the browser manager: attached to the user's Firefox through the extension.

``FirefoxMode`` is mixed into ``BrowserManager`` (kept here because ``browser.py`` is
near its line cap). While ``firefox`` is set, the managed Playwright browser is
stopped, tools act in the shared Firefox tab, and every tool outside the Firefox
allowlist is refused by the server's middleware.
"""

import asyncio
from typing import NamedTuple

from browsercontrol.config import config
from browsercontrol.firefox.attachment import ElementRef, FirefoxAttachment
from browsercontrol.firefox.bridge import Bridge
from browsercontrol.firefox.pairing import Pairing
from browsercontrol.session import Session
from browsercontrol.som import SetOfMarks, TabHandle

# How long connect waits for an extension that is already paired and sharing a tab.
ALREADY_SHARING_WAIT_S = 3.0
_POLL_S = 0.05


class FirefoxModeError(RuntimeError):
    """A Playwright-only action was attempted while attached to Firefox."""

    def __init__(self) -> None:
        super().__init__(
            "This action needs BrowserControl's own browser, but the agent is attached to Firefox."
        )


class FirefoxConnectStatus(NamedTuple):
    """The result of connecting: a code to pair with, or whether a tab is already shared."""

    pairing_code: str | None
    tab_shared: bool
    title: str | None


class FirefoxMode:
    """The Firefox half of ``BrowserManager``."""

    firefox: FirefoxAttachment | None = None
    _som: SetOfMarks

    @property
    def session(self) -> Session:
        raise NotImplementedError

    @property
    def tab(self) -> TabHandle:
        raise NotImplementedError

    async def stop(self) -> None:
        raise NotImplementedError

    async def connect_firefox(self) -> FirefoxConnectStatus:
        """Attach to Firefox: stop the managed browser, then wait for the extension."""
        firefox = self.firefox
        if firefox is None:
            await self.stop()
            bridge = Bridge(
                Pairing(config.firefox_pairing_file),
                config.firefox_port,
                request_timeout_s=config.timeout_ms / 1000,
            )
            await bridge.start()
            firefox = self.firefox = FirefoxAttachment(bridge)
        pairing = firefox.bridge.pairing
        if pairing.is_paired or firefox.bridge.connected:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + ALREADY_SHARING_WAIT_S
            while not self.sync_firefox(firefox).has_tab and loop.time() < deadline:
                await asyncio.sleep(_POLL_S)
        if firefox.has_tab:
            tab = firefox.active_tab()
            return FirefoxConnectStatus(None, True, tab.title or tab.url)
        if firefox.bridge.connected:
            return FirefoxConnectStatus(None, False, None)
        # Not paired, or paired but the extension stayed away (it may have lost its secret).
        return FirefoxConnectStatus(pairing.new_code(), False, None)

    async def disconnect_firefox(self) -> None:
        """Detach from Firefox; BrowserControl's own browser starts on the next tool call."""
        firefox, self.firefox = self.firefox, None
        if firefox is not None:
            await firefox.bridge.stop()
            self._som.clear()

    def sync_firefox(self, firefox: FirefoxAttachment) -> FirefoxAttachment:
        """Apply the extension's tab events and forget the numbering of tabs that left."""
        firefox.apply_events(self.session)
        for key in firefox.take_forgotten():
            self._som.forget(key)
        return firefox

    @property
    def current_url(self) -> str:
        """The active tab's URL, in BrowserControl's own browser or in Firefox."""
        return self.tab.url

    async def resolve_ref(self, element_id: int) -> ElementRef:
        """Resolve an element ID in the shared Firefox tab, re-collecting once like Playwright."""
        if self.firefox is None:
            raise RuntimeError("Not attached to Firefox.")
        return await self._som.resolve(self.tab, element_id, self.firefox.locate)
