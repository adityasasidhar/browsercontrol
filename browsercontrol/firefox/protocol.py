"""The messages between BrowserControl and its Firefox extension (protocol version 1).

The extension connects to the bridge and sends ``hello`` with a nonce. To pair, the
hello carries the code and the bridge answers ``welcome`` with a new secret. Later,
the bridge answers ``challenge`` (its own nonce, and its proof for the extension's
nonce); the extension checks that proof, then sends ``auth`` with its proof for the
bridge's nonce, and the bridge answers ``welcome``. Neither side sends the secret.
Any failure is answered with ``refused`` and the connection is closed.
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

# Labels mixed into each side's proof, so one side's proof can't be replayed as the other's.
PROOF_SERVER = "server"
PROOF_EXTENSION = "extension"
# Nonces shorter than this are refused.
MIN_NONCE_LENGTH = 16


class Hello(TypedDict):
    type: Literal["hello"]
    protocol: int
    nonce: str
    pairingCode: NotRequired[str]


class Challenge(TypedDict):
    type: Literal["challenge"]
    nonce: str
    proof: str


class Auth(TypedDict):
    type: Literal["auth"]
    proof: str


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
