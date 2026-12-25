"""What each tool logs, read back through the generated test (no browser).

A tool that acts without calling log_action, or logs the wrong data, leaves a
generated test that quietly does something else. These tests call the tools
against the mocked manager and render whatever they logged.
"""

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from browsercontrol.browser import BrowserManager
from browsercontrol.config import config
from browsercontrol.tools.emulate import register_emulation_tools
from browsercontrol.tools.interaction import register_interaction_tools
from browsercontrol.tools.network import register_network_tools
from browsercontrol.tools.tabs import register_tab_tools
from tests.test_codegen import body


@pytest.fixture
def actions(mock_browser_manager: MagicMock) -> list[dict[str, Any]]:
    """The action log: the mocked manager records into a real one's session."""
    manager = BrowserManager()
    mock_browser_manager.log_action = manager.log_action
    return manager.session.actions


class TestNetwork:
    @pytest.fixture
    async def mock_route(
        self, use: Any, mock_browser_manager: MagicMock, mock_page: MagicMock
    ) -> Any:
        """The tool, on a context with a real route list."""
        mock_browser_manager.session.routes = []
        mock_browser_manager.session.context = mock_page.context
        return await use(register_network_tools, "network", "mock_route")

    async def test_headers_reach_the_generated_test(
        self, mock_route: Any, actions: list[dict[str, Any]]
    ) -> None:
        await mock_route(url_pattern="/api/", headers={"Access-Control-Allow-Origin": "*"})
        (line,) = body(actions)
        assert line.endswith(
            'content_type="application/json", headers={"Access-Control-Allow-Origin": "*"}))'
        )

    async def test_removing_a_mock_unroutes_the_same_matcher(
        self, mock_route: Any, actions: list[dict[str, Any]]
    ) -> None:
        await mock_route(url_pattern="*/api/data", abort=True)
        await mock_route(url_pattern="*/api/data", remove=True)
        assert body(actions) == [
            'page.context.route(re.compile("^.*/api/data$"), lambda route: route.abort())',
            'page.context.unroute(re.compile("^.*/api/data$"))',
        ]

    async def test_removing_every_mock(
        self, mock_route: Any, actions: list[dict[str, Any]]
    ) -> None:
        await mock_route(url_pattern="/a", abort=True)
        await mock_route(url_pattern="/b", abort=True)
        await mock_route(remove=True)
        assert body(actions, "typescript")[-1] == "await page.context().unrouteAll();"

    async def test_removing_nothing_logs_nothing(
        self, mock_route: Any, actions: list[dict[str, Any]]
    ) -> None:
        assert await mock_route(url_pattern="/none", remove=True) == "No matching mocks are active."
        assert actions == []


class TestClickAt:
    @pytest.fixture
    async def click(self, use: Any, mock_browser_manager: MagicMock) -> Any:
        mock_browser_manager.image_scale = 0.5  # screenshots at half the page's size
        return await use(register_interaction_tools, "interaction", "click")

    async def test_logs_the_page_coordinates(
        self, click: Any, actions: list[dict[str, Any]]
    ) -> None:
        await click(x=10, y=21)
        await click(x=10, y=21, button="right", count=2)
        assert body(actions) == [
            "page.mouse.click(20, 42)",
            'page.mouse.click(20, 42, button="right", click_count=2)',
        ]

    async def test_a_failed_click_logs_nothing(
        self, click: Any, actions: list[dict[str, Any]], mock_page: MagicMock
    ) -> None:
        mock_page.mouse.click.side_effect = TimeoutError("busy")
        with pytest.raises(RuntimeError):
            await click(x=10, y=21)
        assert actions == []


class TestTabs:
    @pytest.fixture
    async def tabs(self, use: Any) -> Any:
        return await use(register_tab_tools, "tabs", "tabs")

    async def test_new_switch_and_close(
        self, tabs: Any, actions: list[dict[str, Any]], mock_browser_manager: MagicMock
    ) -> None:
        mock_browser_manager.close_tab.side_effect = [False, True]  # the active tab is index 1
        await tabs(action="new", url="https://example.com/b")
        await tabs(action="switch", index=1)
        await tabs(action="close", index=0)
        await tabs(action="close", index=1)
        assert body(actions) == [
            "page = page.context.new_page()",
            'page.goto("https://example.com/b")',
            "page = page.context.pages[1]",
            "page.bring_to_front()",
            "page.context.pages[0].close()",
            "page.close()",
            "page = page.context.pages[-1] if page.context.pages else page.context.new_page()",
        ]

    async def test_a_failed_switch_logs_nothing(
        self, tabs: Any, actions: list[dict[str, Any]], mock_browser_manager: MagicMock
    ) -> None:
        mock_browser_manager.switch_to_tab = AsyncMock(side_effect=ValueError("out of range"))
        with pytest.raises(RuntimeError, match="out of range"):
            await tabs(action="switch", index=5)
        assert actions == []


class TestEmulate:
    @pytest.fixture
    async def emulate(
        self,
        use: Any,
        mock_browser_manager: MagicMock,
        mock_page: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> Any:
        """The tool, with one open tab and a stub for the CDP session behind it."""
        mock_page.context.pages = [mock_page]
        mock_browser_manager.session.emulation = {}
        mock_browser_manager.engine = "chromium"
        mock_browser_manager.device_descriptor.return_value = {
            "viewport": {"width": 390, "height": 664},
            "user_agent": "iPhone",
        }
        monkeypatch.setattr("browsercontrol.emulation.cdp", AsyncMock())
        monkeypatch.setattr(config, "viewport_width", 1024)
        monkeypatch.setattr(config, "viewport_height", 700)
        return await use(register_emulation_tools, "emulate", "emulate")

    async def test_every_setting_in_the_tools_order(
        self, emulate: Any, actions: list[dict[str, Any]]
    ) -> None:
        await emulate(
            device="iPhone 13",
            width=500,
            height=600,
            color_scheme="dark",
            timezone="Asia/Tokyo",
            latitude=48.85,
            longitude=2.35,
            network="offline",
        )
        assert body(actions) == [
            '# emulate(device="iPhone 13") replays the screen size only: the user agent and touch '
            "input need a new context",
            "for tab in page.context.pages:",
            '    tab.set_viewport_size({"width": 390, "height": 664})',
            "page.reload()",
            "for tab in page.context.pages:",
            '    tab.set_viewport_size({"width": 500, "height": 600})',
            'page.context.grant_permissions(["geolocation"])',
            'page.context.set_geolocation({"latitude": 48.85, "longitude": 2.35, "accuracy": 10})',
            '# emulate(timezone="Asia/Tokyo") is not replayed: set timezone_id when creating the '
            "context",
            "page.context.set_offline(True)",
            "for tab in page.context.pages:",
            '    tab.emulate_media(color_scheme="dark")',
        ]

    async def test_desktop_device_throttling_and_reset(
        self, emulate: Any, actions: list[dict[str, Any]]
    ) -> None:
        await emulate(device="none")
        await emulate(network="slow-3g")
        await emulate(reset=True)
        assert body(actions, "typescript") == [
            "for (const tab of page.context().pages()) {",
            "  await tab.setViewportSize({ width: 1024, height: 700 });",
            "}",
            "await page.reload();",
            "await page.context().setOffline(false);",
            '// emulate(network="slow-3g") is not replayed: throttling needs a Chromium CDP '
            "session",
            "await page.context().clearPermissions();",
            "await page.context().setOffline(false);",
            "for (const tab of page.context().pages()) {",
            "  await tab.setViewportSize({ width: 1024, height: 700 });",
            "  await tab.emulateMedia({ colorScheme: null });",
            "}",
            "await page.reload();",
        ]

    async def test_a_rejected_setting_logs_nothing(
        self, emulate: Any, actions: list[dict[str, Any]]
    ) -> None:
        with pytest.raises(RuntimeError, match="Invalid viewport"):
            await emulate(width=0, height=600)
        assert actions == []

    async def test_reset_clears_the_color_scheme(self, emulate: Any, mock_page: MagicMock) -> None:
        # Python's emulate_media(color_scheme=None) leaves the scheme alone; "null" clears it.
        await emulate(reset=True)
        mock_page.emulate_media.assert_awaited_once_with(color_scheme="null")
