"""What each tool logs, read back through the generated test (no browser).

A tool that acts without calling log_action, or logs the wrong data, leaves a
generated test that quietly does something else. These tests call the tools
against the mocked manager and render whatever they logged.
"""

from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import FastMCP

from browsercontrol.codegen import render_test
from browsercontrol.config import config
from browsercontrol.tools.emulate import register_emulation_tools
from browsercontrol.tools.interaction import register_interaction_tools
from browsercontrol.tools.network import register_network_tools
from browsercontrol.tools.tabs import register_tab_tools


@pytest.fixture
def actions(mock_browser_manager: MagicMock) -> list[dict[str, Any]]:
    """The action log, filled by the mocked manager's log_action as the real one would."""
    log: list[dict[str, Any]] = []
    mock_browser_manager.log_action.side_effect = lambda kind, target=None, **data: log.append(
        {"action": kind, "target": target, **data}
    )
    return log


@pytest.fixture
def use(mock_browser_manager: MagicMock) -> Iterator[Callable[..., Any]]:
    """use(register, module, name) -> the tool function, with the module's browser mocked."""
    patchers: list[Any] = []

    async def get(register: Callable[[FastMCP], None], module: str, name: str) -> Any:
        mcp = FastMCP("test")
        register(mcp)
        tool = await mcp.get_tool(name)
        assert tool is not None
        patcher = patch(f"browsercontrol.tools.{module}.browser", mock_browser_manager)
        patcher.start()
        patchers.append(patcher)
        return tool.fn

    yield get
    for patcher in patchers:
        patcher.stop()


def body(actions: list[dict[str, Any]], language: str = "python") -> list[str]:
    """The generated test's body lines, without indentation."""
    code = render_test(actions, "t", language).splitlines()
    if language == "python":
        start = code.index("def test_t(page: Page) -> None:") + 1
        return [line.removeprefix("    ") for line in code[start:]]
    start = code.index('test("t", async ({ page }) => {') + 1
    return [line.removeprefix("  ") for line in code[start:-1]]


class TestNetwork:
    @pytest.fixture
    def routes(self, mock_browser_manager: MagicMock, mock_page: MagicMock) -> MagicMock:
        """mock_route's context: a real route list, and route()/unroute() that do nothing."""
        mock_page.context.route = AsyncMock()
        mock_page.context.unroute = AsyncMock()
        mock_browser_manager.session.routes = []
        mock_browser_manager.session.context = mock_page.context
        return mock_page.context

    async def test_headers_reach_the_generated_test(
        self, use: Any, actions: list[dict[str, Any]], routes: MagicMock
    ) -> None:
        mock_route = await use(register_network_tools, "network", "mock_route")
        await mock_route(url_pattern="/api/", headers={"Access-Control-Allow-Origin": "*"})
        (line,) = body(actions)
        assert line.endswith(
            'content_type="application/json", headers={"Access-Control-Allow-Origin": "*"}))'
        )

    async def test_removing_a_mock_unroutes_the_same_matcher(
        self, use: Any, actions: list[dict[str, Any]], routes: MagicMock
    ) -> None:
        mock_route = await use(register_network_tools, "network", "mock_route")
        await mock_route(url_pattern="*/api/data", abort=True)
        await mock_route(url_pattern="*/api/data", remove=True)
        assert body(actions) == [
            'page.context.route(re.compile("^.*/api/data$"), lambda route: route.abort())',
            'page.context.unroute(re.compile("^.*/api/data$"))',
        ]

    async def test_removing_every_mock(
        self, use: Any, actions: list[dict[str, Any]], routes: MagicMock
    ) -> None:
        mock_route = await use(register_network_tools, "network", "mock_route")
        await mock_route(url_pattern="/a", abort=True)
        await mock_route(url_pattern="/b", abort=True)
        await mock_route(remove=True)
        assert body(actions, "typescript")[-1] == "await page.context().unrouteAll();"

    async def test_removing_nothing_logs_nothing(
        self, use: Any, actions: list[dict[str, Any]], routes: MagicMock
    ) -> None:
        mock_route = await use(register_network_tools, "network", "mock_route")
        assert await mock_route(url_pattern="/none", remove=True) == "No matching mocks are active."
        assert actions == []


class TestClickAt:
    @pytest.fixture
    def mouse(self, mock_browser_manager: MagicMock, mock_page: MagicMock) -> AsyncMock:
        mock_page.mouse.click = AsyncMock()
        mock_browser_manager.image_scale = 0.5  # screenshots at half the page's size
        return mock_page.mouse.click

    async def test_logs_the_page_coordinates(
        self, use: Any, actions: list[dict[str, Any]], mouse: AsyncMock
    ) -> None:
        click = await use(register_interaction_tools, "interaction", "click")
        await click(x=10, y=21)
        await click(x=10, y=21, button="right", count=2)
        assert body(actions) == [
            "page.mouse.click(20, 42)",
            'page.mouse.click(20, 42, button="right", click_count=2)',
        ]

    async def test_a_failed_click_logs_nothing(
        self, use: Any, actions: list[dict[str, Any]], mouse: AsyncMock
    ) -> None:
        mouse.side_effect = TimeoutError("busy")
        click = await use(register_interaction_tools, "interaction", "click")
        with pytest.raises(RuntimeError):
            await click(x=10, y=21)
        assert actions == []


class TestTabs:
    async def test_new_switch_and_close(
        self,
        use: Any,
        actions: list[dict[str, Any]],
        mock_browser_manager: MagicMock,
        mock_page: MagicMock,
    ) -> None:
        mock_page.context.pages = [MagicMock(), mock_page]  # the active tab is index 1
        tabs = await use(register_tab_tools, "tabs", "tabs")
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
        self, use: Any, actions: list[dict[str, Any]], mock_browser_manager: MagicMock
    ) -> None:
        mock_browser_manager.switch_to_tab = AsyncMock(side_effect=ValueError("out of range"))
        tabs = await use(register_tab_tools, "tabs", "tabs")
        with pytest.raises(RuntimeError, match="out of range"):
            await tabs(action="switch", index=5)
        assert actions == []


class TestEmulate:
    @pytest.fixture
    def page(self, mock_browser_manager: MagicMock, mock_page: MagicMock) -> Iterator[MagicMock]:
        """One open tab; the CDP-backed settings are stubbed out."""
        mock_page.is_closed = MagicMock(return_value=False)
        mock_page.context.pages = [mock_page]
        for method in ("set_viewport_size", "emulate_media", "reload"):
            setattr(mock_page, method, AsyncMock())
        for method in ("grant_permissions", "set_geolocation", "set_offline", "clear_permissions"):
            setattr(mock_page.context, method, AsyncMock())
        mock_browser_manager.session.emulation = {}
        mock_browser_manager.engine = "chromium"
        mock_browser_manager.device_descriptor = MagicMock(
            return_value={"viewport": {"width": 390, "height": 664}, "user_agent": "iPhone"}
        )
        with (
            patch("browsercontrol.emulation.apply_device", AsyncMock()),
            patch("browsercontrol.emulation.apply_timezone", AsyncMock()),
            patch("browsercontrol.emulation.apply_network", AsyncMock()),
            patch.object(config, "viewport_width", 1024),
            patch.object(config, "viewport_height", 700),
        ):
            yield mock_page

    async def test_every_setting_in_the_tools_order(
        self, use: Any, actions: list[dict[str, Any]], page: MagicMock
    ) -> None:
        emulate = await use(register_emulation_tools, "emulate", "emulate")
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
        self, use: Any, actions: list[dict[str, Any]], page: MagicMock
    ) -> None:
        emulate = await use(register_emulation_tools, "emulate", "emulate")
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
        self, use: Any, actions: list[dict[str, Any]], page: MagicMock
    ) -> None:
        emulate = await use(register_emulation_tools, "emulate", "emulate")
        with pytest.raises(RuntimeError, match="Invalid viewport"):
            await emulate(width=0, height=600)
        assert actions == []

    async def test_reset_clears_the_color_scheme(
        self, use: Any, actions: list[dict[str, Any]], page: MagicMock
    ) -> None:
        # Python's emulate_media(color_scheme=None) leaves the scheme alone; "null" clears it.
        emulate = await use(register_emulation_tools, "emulate", "emulate")
        await emulate(reset=True)
        page.emulate_media.assert_awaited_once_with(color_scheme="null")
