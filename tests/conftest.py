"""Pytest fixtures for BrowserControl tests."""

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, create_autospec, patch

import pytest
from fastmcp import FastMCP

from browsercontrol.config import config


@pytest.fixture(autouse=True, scope="session")
def _force_headless() -> None:
    """The default is a visible window; tests must never open one (CI has no display)."""
    config.headless = True


def make_mock_page() -> AsyncMock:
    """Build a mock Playwright page.

    Playwright's ``Page`` has both coroutine methods (``goto``, ``screenshot``) and plain
    ones (``is_closed``, ``on``, ``locator``). An ``AsyncMock`` child returns an un-awaited
    coroutine from every call, so the plain ones must be ``MagicMock``: otherwise
    ``page.is_closed()`` is always truthy and Python warns that the coroutine was never awaited.
    """
    page = AsyncMock()
    page.goto = AsyncMock()
    page.go_back = AsyncMock()
    page.go_forward = AsyncMock()
    page.reload = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    page.evaluate = AsyncMock()
    page.screenshot = AsyncMock(return_value=b"fake_screenshot_data")
    page.title = AsyncMock(return_value="Test Page")
    page.close = AsyncMock()
    page.url = "https://example.com"

    # Synchronous Playwright methods
    page.is_closed = MagicMock(return_value=False)
    page.on = MagicMock()
    page.once = MagicMock()
    page.remove_listener = MagicMock()
    page.locator = MagicMock()
    page.get_by_text = MagicMock()

    # Mouse and keyboard
    page.mouse = AsyncMock()
    page.mouse.click = AsyncMock()
    page.mouse.move = AsyncMock()
    page.keyboard = AsyncMock()
    page.keyboard.type = AsyncMock()
    page.keyboard.press = AsyncMock()

    return page


@pytest.fixture
def mock_page():
    """Mock Playwright page object."""
    return make_mock_page()


@pytest.fixture
def page_factory():
    """Build extra mock pages (second tab, popup) with the same sync/async split."""
    return make_mock_page


@pytest.fixture
def mock_context():
    """Mock Playwright browser context."""
    context = AsyncMock()
    context.pages = []
    context.new_page = AsyncMock()
    context.cookies = AsyncMock(return_value=[])
    context.add_cookies = AsyncMock()
    context.clear_cookies = AsyncMock()
    context.close = AsyncMock()
    # Plain (non-coroutine) Playwright methods
    context.on = MagicMock()
    context.once = MagicMock()
    context.remove_listener = MagicMock()
    return context


@pytest.fixture
def mock_browser():
    """Mock Playwright browser."""
    browser = AsyncMock()
    browser.close = AsyncMock()
    return browser


@pytest.fixture
def mock_playwright():
    """Mock Playwright instance."""
    pw = AsyncMock()
    pw.chromium = AsyncMock()
    pw.chromium.launch_persistent_context = AsyncMock()
    pw.firefox = AsyncMock()
    pw.firefox.launch_persistent_context = AsyncMock()
    return pw


@pytest.fixture
def sample_element_map():
    """Sample element map for testing SoM functionality."""
    return {
        1: {
            "tag": "button",
            "text": "Sign In",
            "x": 100,
            "y": 200,
            "width": 80,
            "height": 40,
            "centerX": 140,
            "centerY": 220,
        },
        2: {
            "tag": "input",
            "text": "",
            "x": 50,
            "y": 100,
            "width": 200,
            "height": 30,
            "centerX": 150,
            "centerY": 115,
        },
        3: {
            "tag": "a",
            "text": "Products",
            "x": 300,
            "y": 50,
            "width": 60,
            "height": 20,
            "centerX": 330,
            "centerY": 60,
        },
    }


@pytest.fixture
def temp_recordings_dir():
    """Temporary directory for recording tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def mock_browser_manager(mock_page, mock_context, mock_browser):
    """Mock BrowserManager instance."""
    with patch("browsercontrol.browser.browser") as mock_mgr:
        mock_mgr._browser = mock_browser
        mock_mgr._context = mock_context
        mock_mgr._page = mock_page
        mock_mgr.page = mock_page
        # Not attached to Firefox: a MagicMock attribute would be truthy.
        mock_mgr.firefox = None
        mock_mgr.current_url = mock_page.url
        mock_mgr.ensure_started = AsyncMock()
        mock_mgr.start = AsyncMock()
        mock_mgr.stop = AsyncMock()
        mock_mgr.screenshot_with_som = AsyncMock(return_value=(b"fake_screenshot", {}))
        mock_mgr.get_console_logs = MagicMock(return_value=[])
        mock_mgr.get_network_requests = MagicMock(return_value=[])
        mock_mgr.get_page_errors = MagicMock(return_value=[])
        mock_mgr.create_tab = AsyncMock()
        mock_mgr.switch_to_tab = AsyncMock()
        mock_mgr.close_tab = AsyncMock()
        mock_mgr.list_tabs = AsyncMock(return_value=[])
        mock_mgr.get_element_map = MagicMock(return_value={})
        mock_mgr.shown_element_map = MagicMock(return_value={})
        mock_mgr.resolve_element = AsyncMock(return_value=AsyncMock())
        mock_mgr.settle = AsyncMock()
        mock_mgr.codegen_target = AsyncMock(return_value=None)
        mock_mgr.log_action = MagicMock()
        mock_mgr.drain_notices = MagicMock(return_value=[])
        mock_mgr.response_mode = "image"
        mock_mgr.image_scale = 1.0
        mock_mgr.encode_screenshot = MagicMock(side_effect=lambda data, track_scale=True: data)
        yield mock_mgr


@pytest.fixture
def use(mock_browser_manager, monkeypatch):
    """``await use(register, module, name)`` returns the tool, its module's browser mocked."""

    async def get(register, module, name):
        mcp = FastMCP("test")
        register(mcp)
        tool = await mcp.get_tool(name)
        assert tool is not None, name
        monkeypatch.setattr(f"browsercontrol.tools.{module}.browser", mock_browser_manager)
        return tool.fn

    return get


@pytest.fixture
def firefox_browser_manager(mock_browser_manager):
    """``mock_browser_manager`` attached to Firefox, with one element resolving to tab 7."""
    from browsercontrol.firefox.attachment import ElementRef, FirefoxAttachment

    mock_browser_manager.firefox = create_autospec(FirefoxAttachment, instance=True)
    mock_browser_manager.firefox.active_tab.return_value.tab_id = 7
    mock_browser_manager.resolve_ref = AsyncMock(
        return_value=ElementRef(3, 7, 0, "g1f0-3", None, (0, 0, 10, 10))
    )
    return mock_browser_manager
