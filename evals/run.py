# /// script
# requires-python = ">=3.11"
# dependencies = ["miniwob==1.1.0"]
# ///
"""Run OpenCode against MiniWoB++ once per (task, seed, browser MCP server).

    uv run evals/run.py --model minimax-coding-plan/DeepSeek-Flash --suite core --seeds 0,1,2

Episodes are appended to <out>/episodes.jsonl. Running the same command again skips the
finished ones and retries only those lost to infrastructure errors.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals import arms, fake_model, tasks
from evals.report import load, write_report
from evals.site import Site

SYSTEM = (
    "You operate a web browser through the provided tools. Complete the task on the page by "
    "interacting with it the way a person would, then stop. Do not run JavaScript to change the "
    "page or its score, and do not reload the page. Never ask questions: nobody can answer."
)
PROMPT = (
    "Open {url}\n"
    "The yellow box at the top of the page states the task. Do exactly what it says. You get one "
    "attempt: the page tells you when your answer has been submitted. Then reply DONE."
)
# Not "browser": OpenCode has browser_* tools of its own, and a clash silently drops ours.
SERVER = "br"
# Provider errors that will hit every later episode too, so the run stops instead.
FATAL = ("quota", "free-limit", "go-access", "auth", "billing", "credit")
# OpenCode gives a server 2 s to start, then asks the model without its tools. On a busy
# computer that hits slower servers more, so those attempts are repeated, not scored.
NOT_READY = "the browser server was not ready when the agent started"
ATTEMPTS = 3
CHEATS = ("endEpisode", "WOB_", "sendBeacon", "/result/")


def opencode_config(
    server: dict[str, Any], steps: int, extra: dict[str, Any], system: str = SYSTEM
) -> dict[str, Any]:
    """Allow only the browser tools, plus reading files in the (empty) working directory.

    Playwright MCP writes the page snapshot after each action to a file there and returns its
    path. Every arm gets the same `read` tool, so none is blind and none can use a shell.
    """
    return {
        "$schema": "https://opencode.ai/config.json",
        "mcp": {"servers": {SERVER: {**server, "codemode": False}}},
        "agents": {
            "eval": {
                "description": "Browser evaluation agent",
                "mode": "primary",
                "system": system,
                "steps": steps,
                "permissions": [
                    {"action": "*", "resource": "*", "effect": "deny"},
                    {"action": "read", "resource": "*", "effect": "allow"},
                    {"action": f"{SERVER}_*", "resource": "*", "effect": "allow"},
                ],
            }
        },
        **extra,
    }


def parse_events(
    lines: list[str], launched: float, cheats: tuple[str, ...] = CHEATS
) -> dict[str, Any]:
    """Token, time and tool totals from `opencode run --format json` output."""
    tokens = dict.fromkeys(("input", "cache_read", "cache_write", "output", "reasoning"), 0)
    out: dict[str, Any] = {"steps": 0, "tool_calls": 0, "tool_errors": 0, "peak_context": 0}
    tool_ms = 0
    names: dict[str, int] = {}
    stamps: list[int] = []
    out.update(error=None, cheated=False, reported_cost=0.0)
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        part = event.get("part") or {}
        stamps.append(event.get("timestamp") or 0)
        if event.get("type") == "step_finish":
            used = part.get("tokens") or {}
            cache = used.get("cache") or {}
            step = {
                "input": used.get("input", 0),
                "cache_read": cache.get("read", 0),
                "cache_write": cache.get("write", 0),
                "output": used.get("output", 0),
                "reasoning": used.get("reasoning", 0),
            }
            for key, value in step.items():
                tokens[key] += value
            context = step["input"] + step["cache_read"] + step["cache_write"]
            out["peak_context"] = max(out["peak_context"], context)
            out["steps"] += 1
            out["reported_cost"] += part.get("cost") or 0
        elif event.get("type") == "tool_use":
            state = part.get("state") or {}
            span = state.get("time") or {}
            tool_ms += max(0, (span.get("end") or 0) - (span.get("start") or 0))
            out["tool_calls"] += 1
            out["tool_errors"] += state.get("status") == "error"
            names[part.get("tool", "?")] = names.get(part.get("tool", "?"), 0) + 1
            sent = json.dumps(state.get("input") or {})
            out["cheated"] = out["cheated"] or any(word in sent for word in cheats)
        elif event.get("type") == "error":
            error = event.get("error") or {}
            out["error"] = f"{error.get('type')}: {error.get('message')}"[:300]
    stamps = [s for s in stamps if s]
    out["tokens"] = tokens
    out["tools"] = names
    out["tool_s"] = tool_ms / 1000
    # OpenCode and the MCP server starting, plus the first model response beginning.
    out["startup_s"] = round(min(stamps) / 1000 - launched, 2) if stamps else None
    out["agent_s"] = (max(stamps) - min(stamps)) / 1000 if stamps else 0.0
    return out


def used_browser(parsed: dict[str, Any]) -> bool:
    return any(name.startswith(f"{SERVER}_") for name in parsed["tools"])


def outcome(parsed: dict[str, Any], result: dict[str, Any] | None, loads: int, late: bool) -> str:
    """`infra` episodes are retried and never scored; every other status counts."""
    if parsed["cheated"]:
        return "cheated"
    if result is not None:
        return "pass" if result["reward"] >= 1 else "fail"
    if parsed["error"] or parsed["steps"] == 0 or not used_browser(parsed):
        return "infra"
    if parsed["tool_calls"] and not loads:
        return "no-page"
    return "timeout" if late else "no-answer"


def leftovers(token: str) -> list[int]:
    """Processes started for this episode that are still running."""
    marker = f"BCE_EPISODE={token}".encode()
    found = []
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if marker in (proc / "environ").read_bytes().split(b"\0"):
                found.append(int(proc.name))
        except OSError:
            continue
    return found


def kill_episode(token: str, process: subprocess.Popen[str], grace: float = 0) -> None:
    """Stop the agent and whatever it started: MCP servers may put Chrome in its own group.

    `grace` is how long the servers get to close Chrome themselves, which saves its profile.
    """
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and leftovers(token):
        time.sleep(0.3)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        found = leftovers(token)
        for pid in found:
            with contextlib.suppress(OSError):
                os.kill(pid, sig)
        if not found:
            return
        time.sleep(1 + grace / 4)


def run_agent(
    args: argparse.Namespace, token: str, prompt: str, config: dict[str, Any], tmp: Path
) -> tuple[str, str, float, float]:
    """Run OpenCode on one episode: its output, its errors, when it began, seconds taken."""
    work = tmp / "work"
    folder = tmp / "config"
    work.mkdir()
    folder.mkdir()
    (folder / "opencode.json").write_text(json.dumps(config))
    env = {
        **os.environ,
        "BCE_EPISODE": token,
        "OPENCODE_CONFIG_DIR": str(folder),
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
    }
    command = ["opencode", "run", "--standalone", "--archived", "--format", "json"]
    command += ["--agent", "eval", "--title", "eval", "-m", args.model, "--", prompt]
    launched = time.time()
    begin = time.monotonic()
    process = subprocess.Popen(
        command,
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    timer = threading.Timer(args.timeout, kill_episode, (token, process))
    timer.start()
    stdout, stderr = process.communicate()
    wall = time.monotonic() - begin
    timer.cancel()
    kill_episode(token, process, grace=args.grace)
    return stdout, stderr, launched, wall


class Runner:
    def __init__(self, args: argparse.Namespace, site: Site | None, extra: dict[str, Any]) -> None:
        self.args = args
        self.site = site
        self.extra = extra
        self.chrome = arms.chrome_path()
        self.stop = threading.Event()
        self.retry_wait = 5.0
        self._lock = threading.Lock()
        (args.out / "traces").mkdir(parents=True, exist_ok=True)

    def episode(self, task: str, seed: int, arm: str) -> None:
        """Run one episode, again if the browser server was not ready in time."""
        for attempt in range(1, ATTEMPTS + 1):
            if self.stop.is_set() or self.attempt(task, seed, arm) != NOT_READY:
                return
            if attempt < ATTEMPTS:
                self.stop.wait(self.retry_wait * attempt)

    def attempt(self, task: str, seed: int, arm: str) -> str | None:
        """Run and record one attempt; the infrastructure error that spoiled it, if any."""
        assert self.site is not None  # nosec B101
        token = uuid.uuid4().hex[:12]
        url = self.site.add(token, task, seed)
        with tempfile.TemporaryDirectory(prefix="bce-", ignore_cleanup_errors=True) as tmp:
            server = arms.server_config(arm, self.chrome, Path(tmp))
            server["environment"]["BCE_EPISODE"] = token
            body = opencode_config(server, self.args.steps, self.extra)
            prompt = PROMPT.format(url=url)
            stdout, stderr, launched, wall = run_agent(self.args, token, prompt, body, Path(tmp))
        late = wall >= self.args.timeout
        parsed = parse_events(stdout.splitlines(), launched)
        episode = self.site.episodes[token]
        status = outcome(parsed, episode.result, episode.loads, late)
        if status == "infra" and not parsed["error"]:
            no_step = stderr.strip()[-300:] or "no model step"
            parsed["error"] = NOT_READY if parsed["steps"] else no_step
        row = {
            "task": task,
            "category": tasks.CATEGORY.get(task, "other"),
            "seed": seed,
            "arm": arm,
            "model": self.args.model,
            "status": status,
            "reward": (episode.result or {}).get("reward"),
            "page_loads": episode.loads,
            "wall_s": round(wall, 2),
            **parsed,
        }
        return self.record(row, stdout)

    def record(self, row: dict[str, Any], stdout: str) -> str | None:
        """Save one attempt; returns the infrastructure error that spoiled it, if any."""
        name = f"{row['task']}-{row['seed']}-{row['arm']}"
        with self._lock:
            (self.args.out / "traces" / f"{name}.jsonl").write_text(stdout)
            with (self.args.out / "episodes.jsonl").open("a") as file:
                file.write(json.dumps(row) + "\n")
            label = f"{row['task']}#{row['seed']}"
            print(
                f"{row['status']:9} {row['arm']:20} {label}  {row['wall_s']:5.0f}s  "
                f"{row['steps']} steps",
                flush=True,
            )
        if row["status"] != "infra":
            return None
        if any(word in row["error"].lower() for word in FATAL):
            self.stop.set()
            print(f"Stopping: {row['error']}\nRun the same command again to resume.")
        return str(row["error"])


def finished(out: Path) -> set[tuple[str, int, str]]:
    path = out / "episodes.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []
    return {(r["task"], r["seed"], r["arm"]) for r in rows if r["status"] != "infra"}


def miniwob_html() -> Path:
    spec = importlib.util.find_spec("miniwob")  # located, not imported: only its HTML is used
    if spec is None or spec.origin is None:
        raise SystemExit("miniwob is missing: start this script with `uv run evals/run.py`")
    return Path(spec.origin).parent / "html"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", default="minimax-coding-plan/DeepSeek-Flash")
    parser.add_argument("--suite", choices=tasks.SUITES, default="smoke")
    parser.add_argument("--tasks", help="comma-separated MiniWoB++ tasks, instead of a suite")
    parser.add_argument("--arms", default=",".join(arms.ARMS))
    parser.add_argument("--seeds", default="0")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--steps", type=int, default=30, help="model steps allowed per episode")
    parser.add_argument("--timeout", type=float, default=300, help="seconds per episode")
    parser.add_argument("--out", type=Path, required=False)
    parser.add_argument(
        "--selfcheck",
        action="store_true",
        help="drive every server with a scripted model instead of an LLM (free, about 30 s)",
    )
    args = parser.parse_args()
    args.grace = 0
    known = (*arms.ARMS, *arms.EXTRA_ARMS)
    if bad := [a for a in args.arms.split(",") if a not in known]:
        parser.error(f"unknown arm {bad[0]}; choose from {', '.join(known)}")
    if args.out is None:
        name = f"{args.model.split('/')[-1]}-{'custom' if args.tasks else args.suite}"
        args.out = arms.ROOT / "evals" / "results" / name
    return args


def selfcheck(args: argparse.Namespace) -> None:
    """Prove that every server reaches the page, gets scored, and has all its tools."""
    with tempfile.TemporaryDirectory(prefix="bce-check-") as tmp, Site(miniwob_html()) as site:
        args.out, args.model, args.timeout = Path(tmp), "fake/fake", 70
        every = (*arms.ARMS, *arms.EXTRA_ARMS)
        with fake_model.serve() as fake, ThreadPoolExecutor(len(every)) as pool:
            runner = Runner(args, site, {"providers": {"fake": fake.provider}})
            list(pool.map(lambda arm: runner.episode("click-test", 0, arm), every))
        by_arm, lost = load(args.out)
        if lost:
            print(f"{lost} attempts repeated: {NOT_READY}, or another infrastructure error")
        problems = []
        for arm in every:
            row = by_arm.get(arm, {}).get(("click-test", 0))
            if row is None or row["status"] != "pass":
                problems.append(f"{arm}: {row and row['status']}")
        for names in fake.toolsets:
            print(f"{len(names)} tools offered, {fake.schema_chars[names]:,} characters")
            if not lost and not any(name.endswith("click") for name in names):
                problems.append(f"no click tool among {sorted(names)}")
        for trace in sorted((args.out / "traces").iterdir()) if problems else []:
            print(f"--- {trace.name}\n{trace.read_text()[:3000]}")
    if problems:
        raise SystemExit("selfcheck failed: " + "; ".join(problems))
    print("selfcheck passed")


def main() -> None:
    args = parse_args()
    arms.install()
    if args.selfcheck:
        selfcheck(args)
        return
    names = args.tasks.split(",") if args.tasks else tasks.suite_tasks(args.suite)
    done = finished(args.out)
    queue: list[tuple[str, int, str]] = []
    for seed in map(int, args.seeds.split(",")):
        for task in names:
            # Arms run next to each other, in a varying order, so provider slowdowns hit all.
            order = args.arms.split(",")
            random.Random(f"{task}{seed}").shuffle(order)  # nosec B311
            queue += [(task, seed, arm) for arm in order if (task, seed, arm) not in done]
    print(f"{len(queue)} episodes to run, {len(done)} already done, results in {args.out}")
    with Site(miniwob_html()) as site, ThreadPoolExecutor(args.jobs) as pool:
        runner = Runner(args, site, {})
        for future in [pool.submit(runner.episode, *item) for item in queue]:
            future.result()
    print(write_report(args.out))


if __name__ == "__main__":
    main()
