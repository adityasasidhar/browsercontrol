"""Download Playwright's Chromium, on first launch or ahead of time with ``--install-browser``."""

import asyncio
import contextlib
import logging
import os
import signal
import subprocess  # nosec B404
import sys

logger = logging.getLogger("browsercontrol")

INSTALL_TIMEOUT_SECONDS = 300
OUTPUT_TAIL_LINES = 15
KILL_GRACE_SECONDS = 5


class BrowserInstallError(RuntimeError):
    """Chromium could not be downloaded; the message says why and what to run instead."""


def _command(with_deps: bool) -> list[str]:
    command = [sys.executable, "-m", "playwright", "install", "chromium"]
    if with_deps:
        command.append("--with-deps")
    return command


def manual_install_hint() -> str:
    """The command a user can run themselves, with the Linux system-library variant."""
    hint = "Install it yourself with: python -m playwright install chromium"
    if sys.platform.startswith("linux"):
        hint += (
            " (on Linux add --with-deps for the system libraries, which may need sudo, or run "
            "`browsercontrol --install-browser --with-deps`)"
        )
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


async def install_chromium(with_deps: bool = False) -> None:
    """Run ``playwright install chromium``; raise ``BrowserInstallError`` if it fails."""
    logger.info("Installing Chromium browser (one-time setup, can take a few minutes)...")
    try:
        process = await asyncio.create_subprocess_exec(
            *_command(with_deps),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            # Own process group, so a timeout can kill the Node driver too.
            start_new_session=sys.platform != "win32",
        )
    except OSError as exc:
        raise BrowserInstallError(
            f"Could not start the Chromium installer: {exc}. {manual_install_hint()}"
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
            f"Installing Chromium timed out after {INSTALL_TIMEOUT_SECONDS}s.\n"
            f"{_tail(b''.join(chunks).decode('utf-8', errors='replace'))}\n"
            f"{manual_install_hint()}"
        ) from exc
    # The process has exited; its pipe closes with it unless a child kept it open.
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(reader, timeout=KILL_GRACE_SECONDS)
    reader.cancel()

    output = _tail(b"".join(chunks).decode("utf-8", errors="replace"))
    if process.returncode != 0:
        raise BrowserInstallError(
            f"Installing Chromium failed (exit code {process.returncode}).\n{output}\n"
            f"{manual_install_hint()}"
        )
    logger.info("Chromium installed successfully.")


def install_browser_cli(with_deps: bool = False) -> int:
    """``browsercontrol --install-browser``: install Chromium now, streaming Playwright's output."""
    print("Installing Chromium for BrowserControl...", file=sys.stderr)
    try:
        result = subprocess.run(_command(with_deps), check=False)  # nosec B603
    except OSError as exc:
        print(f"Could not start the Chromium installer: {exc}", file=sys.stderr)
        return 1
    if result.returncode != 0:
        print(manual_install_hint(), file=sys.stderr)
    return result.returncode
