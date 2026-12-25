import logging
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastmcp import FastMCP

from browsercontrol.browser import browser
from browsercontrol.codegen import render_test
from browsercontrol.config import config
from browsercontrol.elements import strip_marks
from browsercontrol.pointer import HIDE_POINTER_STYLE

logger = logging.getLogger(__name__)

# Recording state
_recording_path: Path | None = None
_recording_active: bool = False


def register_recording_tools(mcp: FastMCP) -> None:
    """Register session recording tools with the MCP server."""

    async def _start_recording(name: str = "") -> str:
        """
        Start recording the browser session as a Playwright trace.
        The trace will be saved by recording(action="stop"). Also restarts the
        action log, so export_test() afterwards covers exactly this recording.

        Args:
            name: Optional name for the recording (default: timestamp)

        Returns:
            Status message
        """
        global _recording_path, _recording_active

        await browser.ensure_started()

        if _recording_active:
            return "Recording already in progress. Call recording(action='stop') first."

        # Create recordings directory
        recordings_dir = config.recordings_dir
        recordings_dir.mkdir(parents=True, exist_ok=True)

        # Generate filename
        if not name:
            name = datetime.now().strftime("%Y%m%d_%H%M%S")

        _recording_path = recordings_dir / f"{name}.zip"

        # Start tracing on the context
        await browser.page.context.tracing.start(screenshots=True, snapshots=True, sources=True)

        _recording_active = True
        browser.clear_action_log()
        logger.info(f"Started recording: {_recording_path}")

        return (
            f"Recording started: {_recording_path.name}\nCall recording(action='stop') when done."
        )

    async def _stop_recording() -> str:
        """
        Stop recording and save the session trace.

        Returns:
            Path to saved recording
        """
        global _recording_path, _recording_active

        await browser.ensure_started()

        if not _recording_active:
            return "No recording in progress. Call recording(action='start') first."

        await browser.page.context.tracing.stop(path=str(_recording_path))
        result_path = _recording_path

        _recording_active = False
        _recording_path = None

        logger.info(f"Recording saved: {result_path}")

        return f"Recording saved: {result_path}\nView with: npx playwright show-trace {result_path}"

    async def _take_snapshot(name: str = "") -> str:
        """
        Take a named snapshot (screenshot + HTML) for later reference.

        Args:
            name: Optional name for the snapshot (default: timestamp)

        Returns:
            Paths to saved snapshot files
        """
        try:
            await browser.ensure_started()

            # Create snapshots directory
            snapshots_dir = config.snapshots_dir
            snapshots_dir.mkdir(parents=True, exist_ok=True)

            # Generate filename
            if not name:
                name = datetime.now().strftime("%Y%m%d_%H%M%S")

            # Save screenshot
            screenshot_path = snapshots_dir / f"{name}.png"
            await browser.page.screenshot(path=str(screenshot_path), style=HIDE_POINTER_STYLE)

            # Save HTML
            html_path = snapshots_dir / f"{name}.html"
            html_content = strip_marks(await browser.page.content())
            html_path.write_text(html_content)

            # Save URL
            url_path = snapshots_dir / f"{name}.url"
            url_path.write_text(browser.page.url)

            logger.info(f"Snapshot saved: {screenshot_path}")

            return (
                f"Snapshot saved:\n"
                f"  - {screenshot_path.name}\n"
                f"  - {html_path.name}\n"
                f"  - {url_path.name}"
            )

        except Exception as e:
            logger.error(f"Take snapshot failed: {e}")
            raise RuntimeError(f"Failed to take snapshot: {e}")

    async def _list_recordings() -> str:
        """
        List all saved recordings and snapshots.

        Returns:
            List of recordings
        """
        recordings_dir = config.recordings_dir
        snapshots_dir = config.snapshots_dir

        lines = ["Saved Sessions:\n"]

        # List recordings
        if recordings_dir.exists():
            recordings = list(recordings_dir.glob("*"))
            if recordings:
                lines.append("Recordings:")
                for r in sorted(recordings)[-10:]:  # Last 10
                    size = r.stat().st_size // 1024
                    lines.append(f"  {r.name} ({size}KB)")

        # List snapshots
        if snapshots_dir.exists():
            snapshots = list(snapshots_dir.glob("*.png"))
            if snapshots:
                lines.append("\nSnapshots:")
                for s in sorted(snapshots)[-10:]:  # Last 10
                    lines.append(f"  {s.stem}")

        if len(lines) == 1:
            lines.append("No recordings or snapshots found.")

        return "\n".join(lines)

    @mcp.tool()
    async def recording(
        action: Literal["start", "stop", "snapshot", "list"] = "list",
        name: str = "",
    ) -> str:
        """
        Record the session as a Playwright trace, or save snapshots.

        - "start": start a trace (and restart the action log, so export_test()
          afterwards covers exactly this recording).
        - "stop": stop and save the trace; open it with `playwright show-trace`.
        - "snapshot": save a screenshot and the page HTML for later reference.
        - "list" (default): the saved recordings and snapshots.

        Args:
            action: "start", "stop", "snapshot", or "list" (default)
            name: For "start" and "snapshot": a file name (default: timestamp)
        """
        if action == "start":
            return await _start_recording(name)
        if action == "stop":
            return await _stop_recording()
        if action == "snapshot":
            return await _take_snapshot(name)
        return await _list_recordings()

    @mcp.tool()
    async def export_test(
        name: str = "", language: Literal["python", "typescript"] = "python", clear: bool = False
    ) -> str:
        """
        Turn the actions taken so far into a replayable Playwright test file.

        Covers navigation, clicks (also at x, y), hovers, typing, keys, selects,
        checkboxes, uploads, drags, scrolls, pauses, waits for text, verify checks,
        dialog answers, request mocks and their removal, tabs, and emulation, since
        the session started or since recording(action="start"). Elements are located
        by test id, role and name, label, placeholder, text, or CSS, never by SoM IDs.
        Left as comments: timezone and a device's user agent and touch input, which
        need a new context, and throttling, which needs CDP. Typed passwords become
        environment variables. Review before committing.

        Args:
            name: Test name and file name (default: timestamp)
            language: "python" (pytest-playwright) or "typescript" (@playwright/test)
            clear: Empty the action log afterwards, to start the next test fresh
        """
        try:
            await browser.ensure_started()
            actions = browser.get_action_log()
            stem = Path(name).name or datetime.now().strftime("session_%Y%m%d_%H%M%S")
            code = render_test(actions, stem, language)

            out_dir = config.generated_tests_dir
            out_dir.mkdir(parents=True, exist_ok=True)
            slug = "".join(c if c.isalnum() else "_" for c in stem.lower()).strip("_")
            filename = f"test_{slug}.py" if language == "python" else f"{slug}.spec.ts"
            path = out_dir / filename
            path.write_text(code, encoding="utf-8")
            if clear:
                browser.clear_action_log()
            run = f"pytest {path}" if language == "python" else f"npx playwright test {path}"
            return f"Wrote {len(actions)} action(s) to {path}\nRun with: {run}\n\n{code}"
        except Exception as e:
            logger.error(f"Export test failed: {e}")
            raise RuntimeError(f"Export test failed: {e}")

    logger.debug("Registered recording tools")
