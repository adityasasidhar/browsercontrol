"""The browser MCP servers under test.

Every arm gets the same Chrome binary, viewport, headless mode and a throwaway profile, and
otherwise keeps its own defaults: that is what a user gets after installing it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "evals" / ".tools"
WIDTH, HEIGHT = 1280, 720
PACKAGES = {"@playwright/mcp": "0.0.88", "chrome-devtools-mcp": "1.17.0"}
ARMS = ("browsercontrol", "playwright", "chrome-devtools")
EXTRA_ARMS = ("browsercontrol-text", "browsercontrol-core", "browsercontrol-on-demand")
# Run BrowserControl from another checkout, such as a worktree, with this one's dependencies.
SOURCE = Path(os.environ.get("BCE_SOURCE", ROOT)).resolve()


def chrome_path() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium"):
        if found := shutil.which(name):
            return found
    raise SystemExit("Google Chrome or Chromium must be on PATH")


def install() -> None:
    """Install the pinned npm servers once, so npx start-up never counts against them."""
    if all((TOOLS / "node_modules" / p / "package.json").is_file() for p in PACKAGES):
        return
    TOOLS.mkdir(exist_ok=True)
    (TOOLS / "package.json").write_text('{"private": true}\n')
    specs = [f"{name}@{version}" for name, version in PACKAGES.items()]
    env = {**os.environ, "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1"}
    command = ["npm", "install", "--save-exact", *specs]
    subprocess.run(command, cwd=TOOLS, env=env, check=True)


def server_config(
    arm: str, chrome: str, workdir: Path, *, keep_profile: bool = False
) -> dict[str, Any]:
    """The OpenCode `mcp.servers` entry for one arm.

    `keep_profile` makes every arm use `workdir/profile` and leave it behind, for benchmarks
    that read a site's final state from the browser's local storage.
    """
    profile = str(workdir / "profile")
    binaries = TOOLS / "node_modules" / ".bin"
    env: dict[str, str] = {}
    if arm.startswith("browsercontrol"):
        command = [str(ROOT / ".venv" / "bin" / "python"), "-m", "browsercontrol"]
        env = {
            "PYTHONPATH": str(SOURCE),
            "BROWSER_EXECUTABLE_PATH": chrome,
            "BROWSER_HEADLESS": "true",
            "BROWSER_USER_DATA_DIR": profile,
            "BROWSER_VIEWPORT_WIDTH": str(WIDTH),
            "BROWSER_VIEWPORT_HEIGHT": str(HEIGHT),
        }
        if arm.endswith("-text"):
            env["BROWSER_RESPONSE_MODE"] = "text"
        elif arm.endswith("-core"):
            env["BROWSER_TOOLSETS"] = "core"
        elif arm.endswith("-on-demand"):
            env["BROWSER_TOOL_LOADING"] = "on-demand"
    elif arm == "playwright":
        command = [str(binaries / "playwright-mcp"), "--headless"]
        command += ["--user-data-dir", profile] if keep_profile else ["--isolated"]
        command += ["--executable-path", chrome, "--viewport-size", f"{WIDTH}x{HEIGHT}"]
    elif arm == "chrome-devtools":
        command = [str(binaries / "chrome-devtools-mcp"), "--headless"]
        command += ["--userDataDir", profile] if keep_profile else ["--isolated"]
        command += ["--executablePath", chrome, "--viewport", f"{WIDTH}x{HEIGHT}"]
        command += ["--no-usage-statistics", "--no-performance-crux"]
    else:
        raise ValueError(f"unknown arm: {arm}")
    return {"type": "local", "command": command, "environment": env}
