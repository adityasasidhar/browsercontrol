"""One shared Firefox tab as a Set of Marks tab handle, and the errors of Firefox operations."""

import base64
from collections.abc import Hashable
from dataclasses import dataclass
from typing import Any

from browsercontrol.elements import StaleElementError, _place
from browsercontrol.firefox.bridge import Bridge, BridgeError
from browsercontrol.firefox.messages import RESTRICTED_PAGE, WAITING_FOR_TAB

# Fields of a collected element that only the extension needs.
_TRANSPORT_FIELDS = ("box", "frameId", "doc")


class NoSharedTabError(RuntimeError):
    """No Firefox tab is shared with the agent."""

    def __init__(self) -> None:
        super().__init__(WAITING_FOR_TAB)


class FirefoxRestrictedError(RuntimeError):
    """Firefox keeps extensions out of this page."""

    def __init__(self, url: str) -> None:
        super().__init__(RESTRICTED_PAGE.format(url=url or "this page"))


class ElementDisabledError(Exception):
    """The element is disabled, so the action was not attempted."""

    def __init__(self, element_id: int) -> None:
        super().__init__(f"Element {element_id} is disabled")
        self.element_id = element_id


@dataclass(frozen=True)
class ElementRef:
    """Where a numbered element lives in Firefox, and what it looked like when numbered."""

    element_id: int
    tab_id: int
    frame_id: int
    ref: str
    fp: str | None
    local: tuple[float, float, float, float]

    def to_args(self) -> dict[str, Any]:
        """The protocol's ``target``: the extension re-checks it before acting."""
        return {"frameId": self.frame_id, "ref": self.ref, "fp": self.fp, "local": list(self.local)}


def translate(error: BridgeError, element_id: int | None = None) -> Exception:
    """Turn an extension error into the exception the tools already handle."""
    if error.kind in ("stale", "not_found") and element_id is not None:
        reason = str(error) if error.kind == "stale" else "it is no longer on the page"
        return StaleElementError(element_id, reason)
    if error.kind == "disabled" and element_id is not None:
        return ElementDisabledError(element_id)
    if error.kind == "restricted":
        return FirefoxRestrictedError(str(error))
    if error.kind == "no_tab":
        return NoSharedTabError()
    return RuntimeError(str(error))


class FirefoxTab:
    """A tab the user shared (or the agent opened) in Firefox."""

    def __init__(self, bridge: Bridge, tab_id: int, url: str, title: str = "") -> None:
        self.bridge = bridge
        self.tab_id = tab_id
        self.title = title
        self._url = url

    @property
    def key(self) -> Hashable:
        return ("firefox", self.tab_id)

    @property
    def url(self) -> str:
        return self._url

    @url.setter
    def url(self, value: str) -> None:
        self._url = value

    def is_closed(self) -> bool:
        # Closed tabs are dropped from the attachment and forgotten by Set of Marks.
        return False

    async def collect(self, generation: int) -> tuple[list[dict[str, Any]], str | None]:
        result = await self._request("collect", {"tabId": self.tab_id, "generation": generation})
        self._url = str(result.get("url") or self._url)
        elements = []
        for raw in result.get("elements", []):
            fields = {k: v for k, v in raw.items() if k not in _TRANSPORT_FIELDS}
            elements.append(_place(fields, raw["box"], raw["frameId"], raw.get("doc")))
        doc = result.get("doc")
        return elements, doc if isinstance(doc, str) else None

    async def text(self) -> list[str]:
        return []  # The extension does not report it; get_page_content reads it.

    async def capture(self) -> bytes:
        result = await self._request("capture", {"tabId": self.tab_id})
        return base64.b64decode(result["png"])

    async def _request(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            return await self.bridge.request(op, args)
        except BridgeError as e:
            raise translate(e) from None
