"""A scripted stand-in for the Firefox bridge, shared by the Firefox tests."""

import copy
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

Answer = dict[str, Any] | Exception | Callable[[dict[str, Any]], dict[str, Any]]


class FakeBridge:
    """Answers each op from ``answers`` (a result, an exception, or a function of the args)."""

    def __init__(self, answers: dict[str, Answer] | None = None) -> None:
        self.answers: dict[str, Answer] = dict(answers or {})
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.timeouts: list[float | None] = []
        self.connected = True
        self.port = 9233
        self.pairing = SimpleNamespace(is_paired=True, new_code=lambda: "123456")
        self._events: list[dict[str, Any]] = []

    async def request(
        self, op: str, args: dict[str, Any], timeout_s: float | None = None
    ) -> dict[str, Any]:
        self.calls.append((op, args))
        self.timeouts.append(timeout_s)
        answer = self.answers.get(op, {})
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            return answer(args)
        return copy.deepcopy(answer)

    def emit(self, event: dict[str, Any]) -> None:
        self._events.append({"type": "event", **event})

    def drain_events(self) -> list[dict[str, Any]]:
        events, self._events = self._events, []
        return events

    async def wait_connected(self, timeout_s: float) -> bool:
        return self.connected

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        self.connected = False

    def ops(self) -> list[str]:
        return [op for op, _ in self.calls]


def raw_element(ref: str, x: float, y: float, frame_id: int = 0, doc: str = "d1") -> dict[str, Any]:
    """One element as the extension's collect op returns it."""
    return {
        "tag": "button",
        "text": ref,
        "x": 1,
        "y": 2,
        "width": 30,
        "height": 10,
        "ref": ref,
        "fp": f"fp-{ref}",
        "key": f"k-{ref}",
        "path": f"p-{ref}",
        "frameId": frame_id,
        "doc": doc,
        "box": [x, y, 30, 10],
    }
