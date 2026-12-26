"""Download a Playwright browser on first launch or ahead of time with ``--install-browser``."""

import asyncio
import contextlib
import logging
import os
import signal
import subprocess  # nosec B404
import sys
from pathlib import Path

logger = logging.getLogger("browsercontrol")

INSTALL_TIMEOUT_SECONDS = 300
OUTPUT_TAIL_LINES = 15
KILL_GRACE_SECONDS = 5


class BrowserInstallError(RuntimeError):
    """The browser could not be downloaded."""


class BrowserLaunchError(RuntimeError):
    """The browser is installed but can't start, and downloading another would not help."""


def chrome_problem(error: Exception, profile: Path) -> str:
    """Why an installed Chrome didn't start, in a sentence or two; "" if it isn't installed.

    Raises ``BrowserLaunchError`` when there is no display: any other browser needs one too.
    """
    message = str(error)
    if "is not found at" in message:
        return ""
    if "having a XServer running" in message or "Missing X server" in message:
        raise BrowserLaunchError(
            "The browser window can't open because there is no display. Set BROWSER_HEADLESS=true, "
            "or run the server under a virtual display: xvfb-run browsercontrol"
        ) from error
    if "ProcessSingleton" in message or "already in use" in message:
        return (
            f"its profile {profile} is already in use, probably by another BrowserControl. "
            "Stop that one, or set BROWSER_USER_DATA_DIR to a different directory."
        )
    first_line = message.strip().partition("\n")[0]
    return first_line.removeprefix("BrowserType.launch_persistent_context: ")


def _command(engine: str, with_deps: bool) -> list[str]:
    command = [sys.executable, "-m", "playwright", "install", engine]
    if with_deps:
        command.append("--with-deps")
    return command


def manual_install_hint(engine: str = "chromium") -> str:
    """The command a user can run themselves, with the Linux system-library variant."""
    hint = f"Install it yourself with: python -m playwright install {engine}"
    if sys.platform.startswith("linux"):
        # Name the engine: without --browser the command follows BROWSER_ENGINE, which may differ.
        hint += (
            " (on Linux add --with-deps for the system libraries, which may need sudo, or run "
            f"`browsercontrol --browser {engine} --install-browser --with-deps`)"
        )
    if engine == "firefox":
        return f"{hint}. Or set BROWSER_EXECUTABLE_PATH to a Playwright-compatible Firefox build."
    return (
        f"{hint}. Or point BROWSER_EXECUTABLE_PATH at a Chrome or Chromium you already have, "
        "or set BROWSER_CDP_URL to attach to a running one."
    )


def _tail(output: str) -> str:
    lines = [line for line in output.strip().splitlines() if line.strip()]
    return "\n".join(lines[-OUTPUT_TAIL_LINES:])


def _kill_tree(process: "asyncio.subprocess.Process") -> None:
    """Kill the installer and the Node driver it spawned, which holds its output pipe."""
    if sys.platform != "win32":
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
            return
    with contextlib.suppress(ProcessLookupError):
        process.kill()


async def _collect(stream: asyncio.StreamReader, chunks: list[bytes]) -> None:
    while chunk := await stream.read(4096):
        chunks.append(chunk)


async def install_browser(engine: str = "chromium", *, with_deps: bool = False) -> None:
    """Install the selected Playwright browser, raising ``BrowserInstallError`` on failure."""
    name = engine.capitalize()
    logger.info("Installing %s (one-time setup, can take a few minutes)...", name)
    try:
        process = await asyncio.create_subprocess_exec(
            *_command(engine, with_deps),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            # Own process group, so a timeout can kill the Node driver too.
            start_new_session=sys.platform != "win32",
        )
    except OSError as exc:
        raise BrowserInstallError(
            f"Could not start the {name} installer: {exc}. {manual_install_hint(engine)}"
        ) from exc

    assert process.stdout is not None  # nosec B101 - PIPE was requested above
    chunks: list[bytes] = []
    reader = asyncio.create_task(_collect(process.stdout, chunks))
    try:
        await asyncio.wait_for(asyncio.shield(process.wait()), timeout=INSTALL_TIMEOUT_SECONDS)
    except TimeoutError as exc:
        _kill_tree(process)
        reader.cancel()
        with contextlib.suppress(asyncio.CancelledError, TimeoutError):
            await asyncio.wait_for(process.wait(), timeout=KILL_GRACE_SECONDS)
        raise BrowserInstallError(
            f"Installing {name} timed out after {INSTALL_TIMEOUT_SECONDS}s.\n"
            f"{_tail(b''.join(chunks).decode('utf-8', errors='replace'))}\n"
            f"{manual_install_hint(engine)}"
        ) from exc
    # The process has exited; its pipe closes with it unless a child kept it open.
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(reader, timeout=KILL_GRACE_SECONDS)
    reader.cancel()

    output = _tail(b"".join(chunks).decode("utf-8", errors="replace"))
    if process.returncode != 0:
        raise BrowserInstallError(
            f"Installing {name} failed (exit code {process.returncode}).\n{output}\n"
            f"{manual_install_hint(engine)}"
        )
    logger.info("%s installed successfully.", name)


def install_browser_cli(engine: str = "chromium", *, with_deps: bool = False) -> int:
    """Install the selected browser now, streaming Playwright's output."""
    name = engine.capitalize()
    print(f"Installing {name} for BrowserControl...", file=sys.stderr)
    try:
        result = subprocess.run(_command(engine, with_deps), check=False)  # nosec B603
    except OSError as exc:
        print(f"Could not start the {name} installer: {exc}", file=sys.stderr)
        return 1
    if result.returncode != 0:
        print(manual_install_hint(engine), file=sys.stderr)
    return result.returncode
