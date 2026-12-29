"""Serves MiniWoB++ locally and records each episode's reward.

The page scores itself, so grading does not depend on which MCP server drove it.
Each episode has its own URL (/t/<token>/miniwob/<task>.html), which fixes the seed.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PAGES = Path(__file__).resolve().parent / "pages"  # our own tasks, beside MiniWoB's

# Appended to MiniWoB's core.js. Differences from the original, the same for every server:
# the episode starts on load (no START cover), there is no 10-30 s limit (an LLM step takes
# longer than that), the reward display is hidden so the agent never sees its score, and
# the page ends on a neutral message.
PATCH = """
;(function () {
  var started = false, done = false, start = core.startEpisode;
  core.EPISODE_MAX_TIME = 3600000;
  core.countdownTimer = core.clearTimer = core.canvasDrawClick = function () {};
  var css = document.createElement('style');
  css.textContent = '#reward-display,#click-canvas,#sync-task-cover{display:none!important}';
  document.head.appendChild(css);
  core.startEpisode = function () {
    if (started) return;
    started = true;
    start();
    core.EPISODE_MAX_TIME = 3600000;
    Math.seedrandom(__SEED__);
    core.startEpisodeReal();
  };
  core.endEpisode = function (reward, _proportional, reason) {
    if (done) return;
    done = true;
    clearTimeout(core.EP_TIMER);
    WOB_RAW_REWARD_GLOBAL = reward;
    WOB_DONE_GLOBAL = true;
    navigator.sendBeacon('/result/__TOKEN__', JSON.stringify({
      reward: reward, reason: reason ? String(reason) : null
    }));
    setTimeout(function () {
      document.body.innerHTML = '<h1>Answer submitted. The task is over.</h1>';
    }, 0);
  };
})();
"""


@dataclass
class Episode:
    task: str
    seed: int
    loads: int = 0
    result: dict[str, Any] | None = None


class Site:
    """A threaded HTTP server on a free loopback port."""

    def __init__(self, html_root: Path) -> None:
        self.html_root = html_root
        self.episodes: dict[str, Episode] = {}
        self._server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(_Handler, self, directory=str(html_root))
        )
        self._server.daemon_threads = True

    def __enter__(self) -> Site:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def add(self, token: str, task: str, seed: int) -> str:
        folders = (self.html_root / "miniwob", PAGES)
        if not any((folder / f"{task}.html").is_file() for folder in folders):
            raise ValueError(f"unknown MiniWoB++ task: {task}")
        self.episodes[token] = Episode(task, seed)
        return f"http://127.0.0.1:{self._server.server_port}/t/{token}/miniwob/{task}.html"


class _Handler(SimpleHTTPRequestHandler):
    def __init__(self, site: Site, *args: Any, **kwargs: Any) -> None:
        self.site = site
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:
        if self.path == "/favicon.ico":  # a 404 would add a console error to every result
            self.send_response(204)
            self.end_headers()
            return
        parts = self.path.split("?")[0].split("/", 3)
        episode = self.site.episodes.get(parts[2]) if len(parts) == 4 else None
        if episode is None or parts[1] != "t":
            self.send_error(404)
            return
        token, rest = parts[2], parts[3]
        if rest == f"miniwob/{episode.task}.html":
            episode.loads += 1
            own = PAGES / f"{episode.task}.html"
            if own.is_file():
                self._send(own.read_bytes(), "text/html")
                return
        if rest == "core/core.js":
            patch = PATCH.replace("__SEED__", json.dumps(f"seed-{episode.seed}"))
            source = (self.site.html_root / rest).read_text(encoding="utf-8")
            self._send((source + patch.replace("__TOKEN__", token)).encode(), "text/javascript")
            return
        self.path = f"/{rest}"
        super().do_GET()

    def _send(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if self.path.startswith("/t/"):  # the request that tools-request asks about
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(204)
            self.end_headers()
            return
        episode = self.site.episodes.get(self.path.removeprefix("/result/"))
        if episode is None:
            self.send_error(404)
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        if episode.result is None:  # reloading the page does not buy a second attempt
            episode.result = body
        self.send_response(204)
        self.end_headers()

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *_: Any) -> None:
        pass
