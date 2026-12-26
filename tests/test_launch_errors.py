"""What the agent is told when an installed Chrome is there but won't start.

Playwright's own Chromium is missing in every test here, so the launch falls back to Chrome and
then to a download. The messages are Playwright's, shortened.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from browsercontrol.browser import BrowserManager
from browsercontrol.installer import BrowserInstallError, BrowserLaunchError

MISSING = "BrowserType.launch_persistent_context: Executable doesn't exist at /path/to/chromium"
NO_CHROME = (
    "BrowserType.launch_persistent_context: Chromium distribution 'chrome' is not found at "
    '/opt/google/chrome/chrome\nRun "playwright install chrome"'
)
NO_DISPLAY = """BrowserType.launch_persistent_context: Target page, context or browser has been closed
Browser logs:

║ Looks like you launched a headed browser without having a XServer running.                     ║
Call log:
  - <launching> /opt/google/chrome/chrome --disable-field-trial-config
  - [pid=1][err] ERROR:ui/ozone/platform/x11/ozone_platform_x11.cc:259] Missing X server or $DISPLAY"""
IN_USE = """BrowserType.launch_persistent_context: Failed to create a ProcessSingleton for your profile \
directory. This usually means that the profile is already in use by another instance of Chromium.
Call log:
  - <launching> /opt/google/chrome/chrome --disable-field-trial-config"""
CRASH = """BrowserType.launch_persistent_context: Target page, context or browser has been closed
Call log:
  - <launching> /opt/google/chrome/chrome --disable-field-trial-config"""


@pytest.fixture
def install(mock_playwright: Any, tmp_path: Path) -> Iterator[AsyncMock]:
    """The Chromium download, which fails; the launch is wired to ``mock_playwright``."""
    failure = BrowserInstallError("Installing Chromium failed: no route to host")
    with (
        patch("browsercontrol.browser.async_playwright") as playwright,
        patch("browsercontrol.browser.config.extension_path", None),
        patch("browsercontrol.browser.config.executable_path", None),
        patch("browsercontrol.browser.config.user_data_dir", tmp_path / "user_data"),
        patch("browsercontrol.browser.install_browser", AsyncMock(side_effect=failure)) as install,
    ):
        playwright.return_value.start = AsyncMock(return_value=mock_playwright)
        yield install


async def _start_error(mock_playwright: Any, chrome_error: str) -> Exception:
    mock_playwright.chromium.launch_persistent_context.side_effect = [
        Exception(MISSING),
        Exception(chrome_error),
    ]
    with pytest.raises(RuntimeError) as caught:
        await BrowserManager().start()
    return caught.value


async def test_missing_display_is_reported_without_a_download(
    mock_playwright: Any, install: AsyncMock
) -> None:
    """Another browser would need the display too, so downloading one can't help."""
    error = await _start_error(mock_playwright, NO_DISPLAY)
    assert isinstance(error, BrowserLaunchError)
    assert "no display" in str(error) and "BROWSER_HEADLESS=true" in str(error)
    assert "Call log" not in str(error)
    install.assert_not_awaited()


async def test_profile_in_use_is_named_when_the_download_fails(
    mock_playwright: Any, install: AsyncMock, tmp_path: Path
) -> None:
    error = await _start_error(mock_playwright, IN_USE)
    install.assert_awaited_once()
    assert isinstance(error, BrowserInstallError)
    assert f"profile {tmp_path / 'user_data-chrome'} is already in use" in str(error)
    assert "BROWSER_USER_DATA_DIR" in str(error)
    assert "no route to host" in str(error)
    assert "Call log" not in str(error)


async def test_other_chrome_failures_keep_their_first_line(
    mock_playwright: Any, install: AsyncMock
) -> None:
    error = await _start_error(mock_playwright, CRASH)
    assert "Google Chrome did not start: Target page, context or browser has been closed" in str(
        error
    )
    assert "no route to host" in str(error) and "Call log" not in str(error)


async def test_chrome_that_is_not_installed_is_not_mentioned(
    mock_playwright: Any, install: AsyncMock
) -> None:
    error = await _start_error(mock_playwright, NO_CHROME)
    assert str(error) == "Installing Chromium failed: no route to host"
