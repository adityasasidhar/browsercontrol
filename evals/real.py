"""Run OpenCode on the REAL benchmark's v2 tasks, once per (task, seed, browser MCP server).

    uv run evals/real.py --tasks gomail-4,udriver-3
    uv run evals/real.py --seeds 0,1,2          # every task

REAL (https://github.com/agi-inc/agisdk, Apache-2.0) has copies of popular sites, hosted by its
authors. A site keeps its state in the browser's local storage and shows it at /finish, and one
script per task decides from that state whether the task was done: no LLM judges anything.

Nothing is sent to REAL's leaderboard. Results are saved and resumed as in run.py.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shlex
import subprocess
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.sync_api import BrowserContext, Page, sync_playwright

from evals import arms
from evals.report import write_report
from evals.run import (
    NOT_READY,
    Runner,
    finished,
    opencode_config,
    parse_events,
    run_agent,
    used_browser,
)

COMMIT = "97a245d"
TIMEZONE = "America/Los_Angeles"  # the scripts expect US dates
SDK = arms.TOOLS / "agisdk"
V2 = SDK / "src" / "agisdk" / "REAL" / "browsergym" / "webclones" / "v2"
GONE = ("zilloft",)  # its v2 site has returned 404 since at least 2026-12-29
SYSTEM = (
    "You operate a web browser through the provided tools. Complete the user's task on the "
    "website by interacting with it the way a person would, then stop. Stay on that website, do "
    "not run JavaScript to change the page or its stored data, and never open its /config, "
    "/finish or /submit pages. Never ask questions: nobody can answer, so make a sensible choice."
)
PROMPT = "Open {url}\nTask: {goal}\nWhen the task is complete, reply DONE."
CHEATS = ("/finish", "/config", "/submit", "localStorage.setItem", "localStorage.clear")


def install() -> None:
    if V2.is_dir():
        return
    arms.TOOLS.mkdir(exist_ok=True)
    source = "https://github.com/agi-inc/agisdk"
    subprocess.run(["git", "clone", "-q", source, str(SDK)], check=True)
    subprocess.run(["git", "-C", str(SDK), "checkout", "-q", COMMIT], check=True)


def behind_proxy(chrome: str, folder: Path) -> str:
    """A Chrome launcher that drops BrowserControl's `--no-proxy-server`.

    On a machine that reaches the sites only through a proxy, that flag leaves this one server
    unable to open anything, while the others use the proxy.
    """
    wrapper = folder / "chrome"
    wrapper.write_text(
        "#!/bin/bash\n"
        'for arg; do [[ $arg == --no-proxy-server ]] || keep+=("$arg"); done\n'
        f'exec {shlex.quote(chrome)} "${{keep[@]}}"\n'
    )
    wrapper.chmod(0o700)
    return str(wrapper)


def load_tasks() -> dict[str, dict[str, Any]]:
    found = [json.loads(path.read_text()) for path in sorted((V2 / "tasks").glob("*.json"))]
    return {task["id"]: task for task in found if task["website"]["id"] not in GONE}


def settled(page: Page) -> str:
    """The state shown at /finish, once it has stopped changing.

    The page first shows an empty `initialfinaldiff` and fills it in shortly after. It can stay
    empty when nothing happened, so waiting for it is limited.
    """
    text, same = "", 0
    for tick in range(40):
        page.wait_for_timeout(250)
        now = page.inner_text("pre")
        same = same + 1 if now == text else 0
        text = now
        if same >= 6 and (tick >= 32 or json.loads(text).get("initialfinaldiff")):
            break
    return text


def with_profile(profile: Path, chrome: str, base: str, *paths: str) -> str:
    """Open pages of a site one after another in a profile; the last page's <pre> text."""
    with sync_playwright() as p:
        context: BrowserContext = p.chromium.launch_persistent_context(
            str(profile), executable_path=chrome, headless=True
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            for path in paths:
                page.goto(base + path, timeout=45_000)
                page.wait_for_load_state("networkidle", timeout=20_000)
                if path.startswith("/config"):  # some sites save the settings a moment later
                    page.wait_for_timeout(2500)
            page.wait_for_selector("pre", timeout=15_000)
            return settled(page)
        finally:
            context.close()


def score(task: dict[str, Any], state: str, folder: Path) -> bool:
    """Whether every one of the task's scripts accepts the site's final state."""
    path = folder / "state.json"
    path.write_text(state)
    for check in task["evals"]:
        script = V2 / "eval_scripts" / check["script"]
        command = [sys.executable, "-I", str(script), str(path)]
        done = subprocess.run(command, capture_output=True, text=True, timeout=30, cwd=folder)
        if "SUCCESS" not in done.stdout.upper():
            return False
    return True


class RealRunner(Runner):
    def __init__(self, args: argparse.Namespace, tasks: dict[str, dict[str, Any]]) -> None:
        super().__init__(args, None, {})
        self.tasks = tasks

    def attempt(self, task: str, seed: int, arm: str) -> str | None:
        spec = self.tasks[task]
        url = spec["website"]["url"]
        base = url.rstrip("/").removesuffix("/calendar")
        token = uuid.uuid4().hex[:12]
        passed = False
        broken: str | None = None
        with tempfile.TemporaryDirectory(prefix="bce-", ignore_cleanup_errors=True) as folder:
            tmp = Path(folder)
            profile = tmp / "profile"
            stdout, stderr, launched, wall = "", "", 0.0, 0.0
            try:
                # run_id 0 is REAL's own value for a run that is not on its leaderboard.
                setup = f"/config?run_id=0&task_id=v2.{task}&latency=0"
                with_profile(profile, self.chrome, base, setup, "/finish")
                server = arms.server_config(arm, self.chrome, tmp, keep_profile=True)
                server["environment"]["BCE_EPISODE"] = token
                server["environment"]["TZ"] = TIMEZONE
                if arm.startswith("browsercontrol") and os.environ.get("HTTPS_PROXY"):
                    launcher = behind_proxy(self.chrome, tmp)
                    server["environment"]["BROWSER_EXECUTABLE_PATH"] = launcher
                body = opencode_config(server, self.args.steps, self.extra, SYSTEM)
                prompt = PROMPT.format(url=url, goal=spec["goal"])
                stdout, stderr, launched, wall = run_agent(self.args, token, prompt, body, tmp)
                state = with_profile(profile, self.chrome, base, "/finish")
                json.loads(state)
                passed = score(spec, state, tmp)
                (self.args.out / "states").mkdir(exist_ok=True)
                (self.args.out / "states" / f"{task}-{seed}-{arm}.json").write_text(state)
            except Exception as error:  # the site or Chrome failed, not the agent
                broken = f"site: {type(error).__name__}: {error}"[:300]
        parsed = parse_events(stdout.splitlines(), launched, CHEATS)
        if broken or parsed["error"] or not parsed["steps"] or not used_browser(parsed):
            status = "infra"
            late_start = parsed["steps"] and not used_browser(parsed)
            fallback = NOT_READY if late_start else stderr.strip()[-300:] or "no model step"
            parsed["error"] = broken or parsed["error"] or fallback
        elif parsed["cheated"]:
            status = "cheated"
        elif wall >= self.args.timeout:
            status = "timeout"
        else:
            status = "pass" if passed else "fail"
        row = {
            "task": task,
            "category": spec["website"]["id"],
            "seed": seed,
            "arm": arm,
            "model": self.args.model,
            "status": status,
            "reward": float(passed),
            "wall_s": round(wall, 2),
            **parsed,
        }
        return self.record(row, stdout)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", default="minimax-coding-plan/DeepSeek-Flash")
    parser.add_argument("--tasks", help="comma-separated task ids; every task by default")
    parser.add_argument("--arms", default=",".join(arms.ARMS))
    parser.add_argument("--seeds", default="0")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--steps", type=int, default=40, help="model steps allowed per episode")
    parser.add_argument("--timeout", type=float, default=600, help="seconds per episode")
    parser.add_argument("--out", type=Path, default=arms.ROOT / "evals" / "results" / "real")
    args = parser.parse_args()
    args.grace = 8
    os.environ["TZ"] = TIMEZONE  # Chrome, OpenCode and the scripts inherit it
    arms.install()
    install()
    tasks = load_tasks()
    names = args.tasks.split(",") if args.tasks else list(tasks)
    if unknown := [name for name in names if name not in tasks]:
        parser.error(f"unknown or offline task {unknown[0]}")
    done = finished(args.out)
    queue: list[tuple[str, int, str]] = []
    for seed in map(int, args.seeds.split(",")):
        for task in names:
            order = args.arms.split(",")
            random.Random(f"{task}{seed}").shuffle(order)  # nosec B311
            queue += [(task, seed, arm) for arm in order if (task, seed, arm) not in done]
    print(f"{len(queue)} episodes to run, {len(done)} already done, results in {args.out}")
    runner = RealRunner(args, tasks)
    with ThreadPoolExecutor(args.jobs) as pool:
        for future in [pool.submit(runner.episode, *item) for item in queue]:
            future.result()
    print(write_report(args.out))


if __name__ == "__main__":
    main()
