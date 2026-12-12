"""The loopback WebSocket bridge the Firefox extension connects to (bridge.py).

An in-process ``websockets`` client plays the extension.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import socket
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from time import monotonic
from typing import Any

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus
from websockets.typing import Origin

from browsercontrol.firefox.bridge import Bridge, BridgeError, PortInUseError
from browsercontrol.firefox.pairing import Pairing, make_proof

EXT_ORIGIN = "moz-extension://4b1d7c2e-0000-4000-8000-000000000000"
NONCE = "ext-nonce-0123456789abcdef"


@pytest.fixture
def pairing(tmp_path: Path) -> Pairing:
    return Pairing(tmp_path / "pairing.json")


@pytest.fixture
async def bridge(pairing: Pairing) -> AsyncIterator[Bridge]:
    b = Bridge(pairing, 0, request_timeout_s=5)
    await b.start()
    yield b
    await b.stop()


async def _open(bridge: Bridge, origin: str = EXT_ORIGIN) -> ClientConnection:
    return await connect(f"ws://127.0.0.1:{bridge.port}/", origin=Origin(origin))


async def _hello(ws: ClientConnection, **fields: Any) -> dict[str, Any]:
    """Send hello (with NONCE unless given; a None field is left out) and return the reply."""
    hello = {"type": "hello", "protocol": 1, "nonce": NONCE, **fields}
    await ws.send(json.dumps({k: v for k, v in hello.items() if v is not None}))
    reply: dict[str, Any] = json.loads(await ws.recv())
    return reply


async def _paired_extension(bridge: Bridge, pairing: Pairing) -> ClientConnection:
    ws = await _open(bridge)
    welcome = await _hello(ws, pairingCode=pairing.new_code())
    assert welcome["type"] == "welcome"
    assert await bridge.wait_connected(2)
    return ws


def _serve(ws: ClientConnection, answer: Callable[[dict[str, Any]], dict[str, Any] | None]) -> None:
    """Answer every request with ``answer(request)``; None means never answer."""

    async def loop() -> None:
        async for raw in ws:
            msg = json.loads(raw)
            reply = answer(msg)
            if reply is not None:
                await ws.send(json.dumps({"type": "response", "id": msg["id"], **reply}))

    asyncio.get_running_loop().create_task(loop())


@pytest.mark.asyncio
async def test_refuses_non_extension_origin(bridge: Bridge) -> None:
    with pytest.raises(InvalidStatus) as e:
        await _open(bridge, origin="https://evil.example")
    assert e.value.response.status_code == 403
    assert not bridge.connected


@pytest.mark.asyncio
async def test_pairs_with_code_and_returns_secret(bridge: Bridge, pairing: Pairing) -> None:
    ws = await _open(bridge)
    welcome = await _hello(ws, pairingCode=pairing.new_code())
    assert welcome["type"] == "welcome" and welcome["secret"]
    assert pairing.is_paired
    assert pairing.check_proof("x", "n", make_proof(welcome["secret"], "x", "n"))
    await ws.close()


def _proof(secret: str, label: str, nonce: str) -> str:
    digest = hmac.new(secret.encode(), f"{label}:{nonce}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


@pytest.mark.asyncio
async def test_connects_by_proving_the_secret_both_ways(bridge: Bridge, pairing: Pairing) -> None:
    secret = pairing.accept_code(pairing.new_code())
    assert secret
    ws = await _open(bridge)
    challenge = await _hello(ws, nonce=NONCE)
    assert challenge["type"] == "challenge"
    assert challenge["proof"] == _proof(secret, "server", NONCE)
    assert len(challenge["nonce"]) >= 16 and challenge["nonce"] != NONCE
    assert secret not in json.dumps(challenge)
    await ws.send(
        json.dumps({"type": "auth", "proof": _proof(secret, "extension", challenge["nonce"])})
    )
    assert json.loads(await ws.recv()) == {"type": "welcome"}
    assert await bridge.wait_connected(2)
    await ws.close()


@pytest.mark.asyncio
async def test_refuses_an_extension_that_cannot_prove_the_secret(
    bridge: Bridge, pairing: Pairing
) -> None:
    pairing.accept_code(pairing.new_code())
    ws = await _open(bridge)
    challenge = await _hello(ws, nonce=NONCE)
    await ws.send(
        json.dumps({"type": "auth", "proof": _proof("guess", "extension", challenge["nonce"])})
    )
    assert json.loads(await ws.recv()) == {"type": "refused", "reason": "unknown secret"}
    assert not bridge.connected


@pytest.mark.asyncio
async def test_unpaired_bridge_refuses_without_a_challenge(bridge: Bridge) -> None:
    ws = await _open(bridge)
    assert await _hello(ws, nonce=NONCE) == {"type": "refused", "reason": "unknown secret"}


@pytest.mark.asyncio
async def test_hello_without_a_nonce_is_refused(bridge: Bridge, pairing: Pairing) -> None:
    secret = pairing.accept_code(pairing.new_code())
    ws = await _open(bridge)
    reply = await _hello(ws, nonce=None, secret=secret)
    assert reply == {"type": "refused", "reason": "unsupported protocol"}


@pytest.mark.asyncio
async def test_refuses_bad_pairing_code(bridge: Bridge, pairing: Pairing) -> None:
    code = pairing.new_code()
    ws = await _open(bridge)
    wrong = "000000" if code != "000000" else "111111"
    assert await _hello(ws, pairingCode=wrong) == {"type": "refused", "reason": "bad pairing code"}


@pytest.mark.asyncio
async def test_second_connection_refused_while_one_is_active(
    bridge: Bridge, pairing: Pairing
) -> None:
    first = await _paired_extension(bridge, pairing)
    second = await _open(bridge)
    assert (await _hello(second, pairingCode="123456"))["reason"] == "busy"
    assert bridge.connected
    await first.close()


@pytest.mark.asyncio
async def test_request_round_trip(bridge: Bridge, pairing: Pairing) -> None:
    ws = await _paired_extension(bridge, pairing)
    _serve(ws, lambda msg: {"ok": True, "result": {"tabs": [], "op": msg["op"]}})
    assert await bridge.request("tabs.list", {}) == {"tabs": [], "op": "tabs.list"}
    await ws.close()


@pytest.mark.asyncio
async def test_error_response_raises_bridge_error_with_kind(
    bridge: Bridge, pairing: Pairing
) -> None:
    ws = await _paired_extension(bridge, pairing)
    _serve(ws, lambda msg: {"ok": False, "kind": "stale", "error": "its content changed"})
    with pytest.raises(BridgeError) as e:
        await bridge.request("click", {"tabId": 1})
    assert e.value.kind == "stale" and str(e.value) == "its content changed"
    await ws.close()


@pytest.mark.asyncio
async def test_request_without_extension_reports_disconnected(bridge: Bridge) -> None:
    with pytest.raises(BridgeError, match="Firefox disconnected"):
        await bridge.request("tabs.list", {})


@pytest.mark.asyncio
async def test_timeout_message_mentions_dialog(bridge: Bridge, pairing: Pairing) -> None:
    ws = await _paired_extension(bridge, pairing)
    _serve(ws, lambda msg: None)
    with pytest.raises(BridgeError, match="showing a dialog"):
        await bridge.request("capture", {}, timeout_s=0.2)
    await ws.close()


@pytest.mark.asyncio
async def test_pending_request_fails_when_extension_disconnects(
    bridge: Bridge, pairing: Pairing
) -> None:
    ws = await _paired_extension(bridge, pairing)
    pending = asyncio.create_task(bridge.request("capture", {}, timeout_s=30))
    await ws.recv()  # the request arrived; the extension goes away without answering
    started = monotonic()
    await ws.close()
    with pytest.raises(BridgeError, match="Firefox disconnected"):
        await pending
    assert monotonic() - started < 1.0
    assert not bridge.connected


@pytest.mark.asyncio
async def test_large_response_is_accepted(bridge: Bridge, pairing: Pairing) -> None:
    ws = await _paired_extension(bridge, pairing)
    big = "A" * (5 * 2**20)
    _serve(ws, lambda msg: {"ok": True, "result": {"png": big}})
    assert len((await bridge.request("capture", {}))["png"]) == 5 * 2**20
    await ws.close()


@pytest.mark.asyncio
async def test_port_in_use_reports_other_process(pairing: Pairing) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        with pytest.raises(PortInUseError, match="another BrowserControl"):
            await Bridge(pairing, port, request_timeout_s=1).start()


@pytest.mark.asyncio
async def test_events_are_queued(bridge: Bridge, pairing: Pairing) -> None:
    ws = await _paired_extension(bridge, pairing)
    await ws.send(json.dumps({"type": "event", "event": "tabClosed", "tabId": 3}))
    for _ in range(50):
        if events := bridge.drain_events():
            break
        await asyncio.sleep(0.01)
    assert events == [{"type": "event", "event": "tabClosed", "tabId": 3}]
    assert bridge.drain_events() == []
    await ws.close()


@pytest.mark.asyncio
async def test_binds_loopback_only(bridge: Bridge) -> None:
    assert bridge.host == "127.0.0.1"
