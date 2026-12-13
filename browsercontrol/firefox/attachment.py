"""The agent's view of the user's Firefox: the shared tabs and the operations on them.

Each method sends one protocol operation through the bridge and turns extension
errors into the exceptions the tools already handle (``StaleElementError`` and
friends). Events from the extension (a tab shared, unshared, closed, or opened
from an agent tab) update the agent's tab list and become notices for the agent.
"""

import logging
from collections.abc import Hashable
from dataclasses import dataclass
from typing import Any, Literal

from browsercontrol.elements import ElementMap, ElementNotFoundError
from browsercontrol.firefox.bridge import Bridge, BridgeError
from browsercontrol.firefox.tab import (
    ElementDisabledError,
    ElementRef,
    FirefoxRestrictedError,
    FirefoxTab,
    NoSharedTabError,
    translate,
)
from browsercontrol.session import Session

__all__ = [
    "ActResult",
    "ElementDisabledError",
    "ElementRef",
    "FillResult",
    "FirefoxAttachment",
    "FirefoxRestrictedError",
    "FirefoxTab",
    "NoSharedTabError",
]

logger = logging.getLogger(__name__)

# Extra time a settle or wait request gets beyond its own budget.
SETTLE_GRACE_S = 5.0
# The network counts as idle after this long with no request in flight (as in Playwright mode).
NETWORK_IDLE_MS = 500


@dataclass
class ActResult:
    """What an action did to the page: DOM mutations seen, and whether the URL changed."""

    mutations: int
    url_changed: bool


@dataclass
class FillResult:
    """How a fill went: the edit kind ("none" when not a text field), and whether the
    field actually typed into is a password field (a wrapper can focus a nested one)."""

    kind: str
    password: bool = False


class FirefoxAttachment:
    """The shared Firefox tabs (in share order) and which one the agent is using."""

    def __init__(self, bridge: Bridge) -> None:
        self.bridge = bridge
        self._tabs: dict[int, FirefoxTab] = {}
        self._active: int | None = None
        self._forgotten: list[Hashable] = []

    # ----- tabs -----------------------------------------------------------

    def active_tab(self) -> FirefoxTab:
        if self._active is None or self._active not in self._tabs:
            raise NoSharedTabError()
        return self._tabs[self._active]

    @property
    def has_tab(self) -> bool:
        return self._active in self._tabs

    def apply_events(self, session: Session) -> None:
        """Apply the extension's tab events and tell the agent what changed."""
        for event in self.bridge.drain_events():
            kind, tab_id = event.get("event"), event.get("tabId")
            if not isinstance(tab_id, int):
                continue
            if kind == "tabShared":
                self._add(tab_id, str(event.get("url") or ""), str(event.get("title") or ""))
                self._active = tab_id
            elif kind in ("tabUnshared", "tabClosed") and tab_id in self._tabs:
                title = self._tabs[tab_id].title or self._tabs[tab_id].url
                self._drop(tab_id)
                session.add_notice(f"Firefox tab '{title}' is no longer shared with the agent.")
            elif (
                kind == "tabCreated"
                and event.get("openerTabId") in self._tabs
                and tab_id not in self._tabs
            ):
                url = str(event.get("url") or "")
                self._add(tab_id, url, "")
                session.add_notice(f"A new tab opened and was shared with the agent: {url}")

    def take_forgotten(self) -> list[Hashable]:
        """Keys of tabs that left, so their Set of Marks state can be dropped."""
        keys, self._forgotten = self._forgotten, []
        return keys

    async def list_tabs(self) -> list[dict[str, Any]]:
        """The agent tabs in order, with the titles and URLs Firefox shows now."""
        result = await self._call("tabs.list", {}, tab=False)
        for fresh in result.get("tabs", []):
            tab = self._tabs.get(fresh.get("tabId"))
            if tab is not None:
                tab.url = str(fresh.get("url") or tab.url)
                tab.title = str(fresh.get("title") or tab.title)
        return [
            {
                "index": i,
                "tabId": t.tab_id,
                "title": t.title,
                "url": t.url,
                "active": t.tab_id == self._active,
            }
            for i, t in enumerate(self._tabs.values())
        ]

    async def new_tab(self, url: str | None) -> None:
        result = await self._call("tabs.create", {"url": url} if url else {}, tab=False)
        tab_id = int(result["tabId"])
        self._add(tab_id, url or "about:blank", "")
        self._active = tab_id

    async def switch_tab(self, index: int) -> None:
        tab = self._at(index)
        await self._call("tabs.activate", {"tabId": tab.tab_id}, tab=False)
        self._active = tab.tab_id

    async def close_tab(self, index: int) -> None:
        tab = self._at(index)
        await self._call("tabs.close", {"tabId": tab.tab_id}, tab=False)
        self._drop(tab.tab_id)

    # ----- elements -------------------------------------------------------

    async def locate(self, element_id: int, elem_map: ElementMap) -> ElementRef:
        """The element's reference, after the extension confirmed it is still the same element."""
        entry = elem_map.get(element_id)
        if entry is None:
            raise ElementNotFoundError(element_id, list(elem_map))
        local = entry["_local"]
        ref = ElementRef(
            element_id,
            self.active_tab().tab_id,
            int(entry["_frame"]),
            str(entry["_ref"]),
            entry.get("_fp"),
            (float(local[0]), float(local[1]), float(local[2]), float(local[3])),
        )
        await self._call("verify", {"target": ref.to_args()}, element_id)
        return ref

    # ----- navigation -----------------------------------------------------

    async def goto(self, url: str) -> str:
        result = await self._call("navigate", {"url": url})
        return self._moved_to(result.get("url"))

    async def history(self, kind: str) -> str:
        result = await self._call("history", {"kind": kind})
        return self._moved_to(result.get("url"))

    async def settle(self, timeout_ms: int) -> bool:
        """Wait for the tab's network to go quiet; False if it stayed busy past the budget.

        Best effort: a page the extension can't wait on counts as settled.
        """
        try:
            result = await self.bridge.request(
                "settle",
                {"tabId": self.active_tab().tab_id, "timeoutMs": timeout_ms},
                timeout_s=timeout_ms / 1000 + SETTLE_GRACE_S,
            )
        except BridgeError as e:
            if e.kind not in ("restricted", "failed", "timeout"):
                raise translate(e) from None
            logger.debug(f"Settle skipped: {e}")
            return e.kind != "timeout"
        return bool(result.get("quiet", True))

    async def wait_for(
        self,
        *,
        text: str | None = None,
        selector: str | None = None,
        state: str = "visible",
        network_idle: bool = False,
        timeout_ms: int,
    ) -> list[str]:
        """Wait until the conditions hold; the ones still unmet at the timeout.

        The extension polls the tab itself, so a wait is one request. Unmet
        conditions are named "text", "selector" and "network".
        """
        args = {
            "text": text,
            "selector": selector,
            "state": state,
            "networkIdle": network_idle,
            "quietMs": NETWORK_IDLE_MS,
            "timeoutMs": timeout_ms,
        }
        result = await self._call("waitFor", args, timeout_s=timeout_ms / 1000 + SETTLE_GRACE_S)
        return [str(p) for p in result.get("pending", [])]

    # ----- actions --------------------------------------------------------

    async def click(self, target: ElementRef, button: str, count: int) -> ActResult:
        args = {"target": target.to_args(), "button": button, "count": count}
        return _act(await self._call("click", args, target.element_id))

    async def click_at(self, x: float, y: float, button: str, count: int) -> ActResult:
        return _act(await self._call("clickAt", {"x": x, "y": y, "button": button, "count": count}))

    async def fill(self, target: ElementRef, text: str) -> FillResult:
        result = await self._call(
            "fill", {"target": target.to_args(), "text": text}, target.element_id
        )
        return FillResult(str(result.get("kind", "none")), bool(result.get("password")))

    async def press(self, key: str) -> bool:
        return bool((await self._call("press", {"key": key})).get("emulated"))

    async def select(self, target: ElementRef, option: str) -> tuple[str, str]:
        """Select a dropdown option by value or visible text: the chosen (label, value)."""
        args = {"target": target.to_args(), "option": option}
        result = await self._call("select", args, target.element_id)
        return str(result.get("label", option)), str(result.get("value", option))

    async def check(self, target: ElementRef, check: bool) -> bool:
        args = {"target": target.to_args(), "check": check}
        return bool((await self._call("check", args, target.element_id)).get("checked"))

    async def scroll(self, dx: int, dy: int) -> None:
        await self._call("scroll", {"dx": dx, "dy": dy})

    async def scroll_edge(self, edge: Literal["top", "bottom"]) -> None:
        await self._call("scroll", {"edge": edge})

    async def scroll_into_view(self, target: ElementRef) -> None:
        await self._call("scrollIntoView", {"target": target.to_args()}, target.element_id)

    async def read_text(self, target: ElementRef) -> str:
        result = await self._call("readText", {"target": target.to_args()}, target.element_id)
        return str(result.get("text", ""))

    async def page_html(self) -> tuple[str, str, str]:
        result = await self._call("html", {})
        tab = self.active_tab()
        tab.title = str(result.get("title") or tab.title)
        return str(result.get("html", "")), tab.title, self._moved_to(result.get("url"))

    async def find_all(self, query: str, role: str, limit: int) -> list[dict[str, Any]]:
        args = {"query": query, "role": role, "limit": limit}
        matches = (await self._call("findAll", args)).get("matches", [])
        return [m for m in matches if isinstance(m, dict)]

    async def find_reveal(self, frame_id: int, tag: str, scroll: bool = True) -> dict[str, Any]:
        """A find match's SoM ref and whether it is in view, after scrolling it into view."""
        return await self._call("findReveal", {"frameId": frame_id, "tag": tag, "scroll": scroll})

    # ----- internals ------------------------------------------------------

    async def _call(
        self,
        op: str,
        args: dict[str, Any],
        element_id: int | None = None,
        tab: bool = True,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        tab_id = self.active_tab().tab_id if tab else None
        if tab_id is not None:
            args = {"tabId": tab_id, **args}
        try:
            return await self.bridge.request(op, args, timeout_s=timeout_s)
        except BridgeError as e:
            if e.kind == "no_tab" and tab_id is not None:
                self._drop(tab_id)
            raise translate(e, element_id) from None

    def _add(self, tab_id: int, url: str, title: str) -> None:
        if tab_id in self._tabs:
            tab = self._tabs[tab_id]
            tab.url, tab.title = url or tab.url, title or tab.title
        else:
            self._tabs[tab_id] = FirefoxTab(self.bridge, tab_id, url, title)

    def _drop(self, tab_id: int) -> None:
        tab = self._tabs.pop(tab_id, None)
        if tab is not None:
            self._forgotten.append(tab.key)
        if self._active == tab_id:
            self._active = next(reversed(self._tabs), None)

    def _at(self, index: int) -> FirefoxTab:
        tabs = list(self._tabs.values())
        if not 0 <= index < len(tabs):
            raise ValueError(f"No shared tab at index {index}. Shared tabs: {len(tabs)}")
        return tabs[index]

    def _moved_to(self, url: Any) -> str:
        tab = self.active_tab()
        if isinstance(url, str) and url:
            tab.url = url
        return tab.url


def _act(result: dict[str, Any]) -> ActResult:
    return ActResult(int(result.get("mutations", 1)), bool(result.get("urlChanged", False)))
