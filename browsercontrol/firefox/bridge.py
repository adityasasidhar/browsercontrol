"""The loopback WebSocket server the BrowserControl Firefox extension connects to.

Extensions cannot listen on a port, so the extension connects out to this
bridge. It binds 127.0.0.1 only, refuses any handshake whose ``Origin`` is not
an extension (web pages cannot forge a ``moz-extension://`` origin), requires
the pairing secret (or a pairing code), and serves one extension at a time.
"""

import asyncio
import contextlib
import errno
import json
import logging
from http import HTTPStatus
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from browsercontrol.firefox.messages import DIALOG_TIMEOUT, DISCONNECTED, PORT_IN_USE
from browsercontrol.firefox.pairing import Pairing
from browsercontrol.firefox.protocol import (
    CLOSE_REFUSED,
    DISCONNECTED_KIND,
    PROTOCOL_VERSION,
    REFUSED_BAD_CODE,
    REFUSED_BUSY,
    REFUSED_PROTOCOL,
    REFUSED_UNKNOWN_SECRET,
    TIMEOUT,
)

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
EXTENSION_ORIGIN = "moz-extension://"
# Screenshots and page HTML exceed the websockets default of 1 MiB.
MAX_MESSAGE_BYTES = 64 * 2**20
# How long a new connection has to say hello.
HELLO_TIMEOUT_S = 10.0


class BridgeError(Exception):
    """A request failed: the extension reported an error, timed out, or went away."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


class PortInUseError(RuntimeError):
    """The bridge's port is taken, most likely by another BrowserControl."""


class Bridge:
    """Request/response channel to the one connected Firefox extension."""

    host = HOST

    def __init__(self, pairing: Pairing, port: int, request_timeout_s: float) -> None:
        self.pairing = pairing
        self.port = port
        self._timeout = request_timeout_s
        self._server: Server | None = None
        self._conn: ServerConnection | None = None
        self._connected = asyncio.Event()
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._next_id = 0
        self._events: list[dict[str, Any]] = []

    @property
    def connected(self) -> bool:
        return self._conn is not None

    async def start(self) -> None:
        try:
            self._server = await serve(
                self._handle,
                HOST,
                self.port,
                process_request=_check_origin,
                max_size=MAX_MESSAGE_BYTES,
            )
        except OSError as e:
            if e.errno == errno.EADDRINUSE or getattr(e, "winerror", None) == 10048:
                raise PortInUseError(PORT_IN_USE.format(port=self.port)) from None
            raise
        self.port = self._server.sockets[0].getsockname()[1]
        logger.info(f"Waiting for the Firefox extension on ws://{HOST}:{self.port}/")

    async def stop(self) -> None:
        conn, self._conn = self._conn, None
        self._connected.clear()
        if conn is not None:
            with contextlib.suppress(Exception):
                await conn.close()
        self._fail_pending()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def wait_connected(self, timeout_s: float) -> bool:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._connected.wait(), timeout_s)
        return self.connected

    async def request(
        self, op: str, args: dict[str, Any], timeout_s: float | None = None
    ) -> dict[str, Any]:
        """Run one operation in the extension and return its result."""
        conn = self._conn
        if conn is None:
            raise BridgeError(DISCONNECTED_KIND, DISCONNECTED)
        timeout = self._timeout if timeout_s is None else timeout_s
        self._next_id += 1
        request_id = self._next_id
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            await conn.send(
                json.dumps({"type": "request", "id": request_id, "op": op, "args": args})
            )
            reply = await asyncio.wait_for(future, timeout)
        except TimeoutError:
            raise BridgeError(TIMEOUT, DIALOG_TIMEOUT.format(seconds=f"{timeout:g}")) from None
        except ConnectionClosed:
            raise BridgeError(DISCONNECTED_KIND, DISCONNECTED) from None
        finally:
            self._pending.pop(request_id, None)
        if not reply.get("ok"):
            raise BridgeError(str(reply.get("kind", "failed")), str(reply.get("error", "")))
        result = reply.get("result")
        return result if isinstance(result, dict) else {}

    def drain_events(self) -> list[dict[str, Any]]:
        events, self._events = self._events, []
        return events

    async def _handle(self, conn: ServerConnection) -> None:
        if not await self._authenticate(conn):
            return
        self._conn = conn
        self._connected.set()
        logger.info("Firefox extension connected")
        try:
            async for raw in conn:
                self._dispatch(raw)
        except ConnectionClosed:
            pass
        except ValueError:
            logger.warning("Closing the Firefox extension connection: a message was not JSON")
            await conn.close()
        finally:
            if self._conn is conn:
                self._conn = None
                self._connected.clear()
                self._fail_pending()
                logger.info("Firefox extension disconnected")

    async def _authenticate(self, conn: ServerConnection) -> bool:
        try:
            hello = json.loads(await asyncio.wait_for(conn.recv(), HELLO_TIMEOUT_S))
        except (TimeoutError, ConnectionClosed, ValueError):
            await conn.close()
            return False
        if not isinstance(hello, dict) or hello.get("type") != "hello":
            await conn.close()
            return False
        welcome: dict[str, Any] = {"type": "welcome"}
        if self._conn is not None:
            reason: str | None = REFUSED_BUSY
        elif hello.get("protocol") != PROTOCOL_VERSION:
            reason = REFUSED_PROTOCOL
        elif isinstance(hello.get("secret"), str):
            reason = None if self.pairing.accept_secret(hello["secret"]) else REFUSED_UNKNOWN_SECRET
        elif isinstance(hello.get("pairingCode"), str):
            secret = self.pairing.accept_code(hello["pairingCode"])
            reason = None if secret else REFUSED_BAD_CODE
            welcome["secret"] = secret
        else:
            reason = REFUSED_UNKNOWN_SECRET
        # Checked again: another extension may have finished its hello meanwhile.
        if reason is None and self._conn is not None:
            reason = REFUSED_BUSY
        if reason is not None:
            with contextlib.suppress(ConnectionClosed):
                await conn.send(json.dumps({"type": "refused", "reason": reason}))
                await conn.close(CLOSE_REFUSED, reason)
            return False
        await conn.send(json.dumps(welcome))
        return True

    def _dispatch(self, raw: str | bytes) -> None:
        msg = json.loads(raw)
        if not isinstance(msg, dict):
            raise ValueError("not an object")
        if msg.get("type") == "response":
            future = self._pending.get(msg.get("id", -1))
            if future is not None and not future.done():
                future.set_result(msg)
        elif msg.get("type") == "event":
            self._events.append(msg)

    def _fail_pending(self) -> None:
        for future in self._pending.values():
            if not future.done():
                future.set_exception(BridgeError(DISCONNECTED_KIND, DISCONNECTED))
        self._pending.clear()


def _check_origin(connection: ServerConnection, request: Request) -> Response | None:
    """Refuse the handshake unless it comes from a Firefox extension."""
    if request.headers.get("Origin", "").startswith(EXTENSION_ORIGIN):
        return None
    return connection.respond(HTTPStatus.FORBIDDEN, "Only the BrowserControl extension\n")
