"""A scripted stand-in for the LLM, so `run.py --selfcheck` costs nothing.

It speaks enough of the OpenAI streaming API to open the page and press its one button, using
whichever server's tools it is offered. It solves only the `click-test` task.
"""

from __future__ import annotations

import json
import re
import threading
from contextlib import contextmanager
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator


def text_of(message: dict[str, Any]) -> str:
    content = message.get("content") or ""
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content)


def next_call(body: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """The next tool call for this conversation, or None to finish."""
    tools = {tool["function"]["name"] for tool in body.get("tools") or []}
    messages = body["messages"]
    results = [text_of(m) for m in messages if m["role"] == "tool"]
    url = re.search(r"http://127\S+", "\n".join(text_of(m) for m in messages))
    if not tools or not url:
        return None
    seen = "\n".join(results)
    if "br_browser_navigate" in tools:  # Playwright MCP
        if not results:
            return "br_browser_navigate", {"url": url[0]}
        if len(results) == 1:
            return "br_browser_snapshot", {}
        ref = re.search(r"button .*?\[ref=(\w+)\]", seen)
        if len(results) == 2 and ref:
            return "br_browser_click", {"element": "button", "target": ref[1]}
    elif "br_navigate_page" in tools:  # Chrome DevTools MCP
        if not results:
            return "br_new_page", {"url": url[0]}
        page = re.search(r"(\d+): [^\n]*\[selected\]", seen)
        page_id = {"pageId": int(page[1])} if page else {}
        if len(results) == 1:
            return "br_take_snapshot", page_id
        uid = re.search(r"uid=(\w+) button", seen)
        if len(results) == 2 and uid:
            return "br_click", {"uid": uid[1], **page_id}
    elif "br_navigate" in tools:  # BrowserControl
        if not results:
            return "br_navigate", {"url": url[0]}
        number = re.search(r"\[(\d+)\][^\n]*Click Me", seen)
        if len(results) == 1 and number:
            return "br_click", {"element_id": int(number[1])}
    return None


class FakeModel:
    """Remembers which tool lists it was offered."""

    def __init__(self) -> None:
        self.schema_chars: dict[frozenset[str], int] = {}
        self.provider: dict[str, Any] = {}

    @property
    def toolsets(self) -> list[frozenset[str]]:
        return list(self.schema_chars)


class Handler(BaseHTTPRequestHandler):
    def __init__(self, fake: FakeModel, *args: Any) -> None:
        self.fake = fake
        super().__init__(*args)

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if tools := body.get("tools"):
            names = frozenset(tool["function"]["name"] for tool in tools)
            self.fake.schema_chars[names] = len(json.dumps(tools))
        call = next_call(body)
        if call is None:
            delta: dict[str, Any] = {"role": "assistant", "content": "DONE"}
        else:
            function = {"name": call[0], "arguments": json.dumps(call[1])}
            tool = {"index": 0, "id": f"call_{len(body['messages'])}", "type": "function"}
            delta = {"role": "assistant", "tool_calls": [{**tool, "function": function}]}
        size = len(json.dumps(body)) // 4
        usage = {"prompt_tokens": size, "completion_tokens": 10, "total_tokens": size + 10}
        head = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "fake"}
        reason = "stop" if call is None else "tool_calls"
        chunks: list[dict[str, Any]] = [
            {**head, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
            {**head, "choices": [{"index": 0, "delta": {}, "finish_reason": reason}]},
            {**head, "choices": [], "usage": usage},
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *_: Any) -> None:
        pass


@contextmanager
def serve() -> Iterator[FakeModel]:
    """Run the fake provider; `provider` is its OpenCode config entry."""
    fake = FakeModel()
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, fake))
    fake.provider = {
        "name": "Fake",
        "package": "@opencode/ai/providers/openai-compatible",
        "settings": {"baseURL": f"http://127.0.0.1:{server.server_port}/v1", "apiKey": "none"},
        "models": {
            "fake": {
                "capabilities": {"tools": True, "input": ["text", "image"], "output": ["text"]},
                "limit": {"context": 1000000, "output": 8192},
            }
        },
    }
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
