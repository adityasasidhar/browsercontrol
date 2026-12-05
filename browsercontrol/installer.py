"""Download Playwright's Chromium, on first launch or ahead of time with ``--install-browser``."""

import asyncio
import logging
import subprocess  # nosec B404
import sys

logger = logging.getLogger("browsercontrol")

INSTALL_TIMEOUT_SECONDS = 300
OUTPUT_TAIL_LINES = 15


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


async def install_chromium(with_deps: bool = False) -> None:
    """Run ``playwright install chromium``; raise ``BrowserInstallError`` if it fails."""
    logger.info("Installing Chromium browser (one-time setup, can take a few minutes)...")
    try:
        process = await asyncio.create_subprocess_exec(
            *_command(with_deps),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
    except OSError as exc:
        raise BrowserInstallError(
            f"Could not start the Chromium installer: {exc}. {manual_install_hint()}"
        ) from exc

    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=INSTALL_TIMEOUT_SECONDS)
    except TimeoutError as exc:
        process.kill()
        await process.wait()
        raise BrowserInstallError(
            f"Installing Chromium timed out after {INSTALL_TIMEOUT_SECONDS}s. "
            f"{manual_install_hint()}"
        ) from exc

    output = _tail(stdout.decode("utf-8", errors="replace"))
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
