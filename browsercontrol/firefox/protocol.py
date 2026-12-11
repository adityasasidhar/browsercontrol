"""The messages between BrowserControl and its Firefox extension (protocol version 1).

The extension connects to the bridge and sends ``hello``; the bridge answers
``welcome`` (with a new secret right after pairing) or ``refused`` and closes.
Then the bridge sends ``request`` messages and the extension answers each with a
``response`` carrying the same id. The extension also sends ``event`` messages
when the user shares, unshares or closes a tab. The operations are a fixed list:
the extension never runs code it receives.
"""

from typing import Any, Literal, NotRequired, TypedDict

PROTOCOL_VERSION = 1

# Error kinds the extension reports in a failed response.
ERROR_KINDS = frozenset({"stale", "not_found", "disabled", "restricted", "no_tab", "failed"})
# Error kinds the bridge itself raises.
TIMEOUT = "timeout"
DISCONNECTED_KIND = "disconnected"

# Close code after a refused hello.
CLOSE_REFUSED = 4401

REFUSED_UNKNOWN_SECRET = "unknown secret"  # nosec B105: a refusal reason, not a secret
REFUSED_BAD_CODE = "bad pairing code"
REFUSED_BUSY = "busy"
REFUSED_PROTOCOL = "unsupported protocol"


class Hello(TypedDict):
    type: Literal["hello"]
    protocol: int
    secret: NotRequired[str]
    pairingCode: NotRequired[str]


class Request(TypedDict):
    type: Literal["request"]
    id: int
    op: str
    args: dict[str, Any]


class Response(TypedDict):
    type: Literal["response"]
    id: int
    ok: bool
    result: NotRequired[dict[str, Any]]
    kind: NotRequired[str]
    error: NotRequired[str]
