"""Argument checks and dispatch of the merged tools (one tool per family, chosen by arguments)."""

from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import FastMCP
from playwright.async_api import Error as PlaywrightError

from browsercontrol.tools.content import register_content_tools
from browsercontrol.tools.devtools import register_devtools
from browsercontrol.tools.emulate import register_emulation_tools
from browsercontrol.tools.extract import register_extract_tools
from browsercontrol.tools.interaction import register_interaction_tools
from browsercontrol.tools.network import register_network_tools
from browsercontrol.tools.recording import register_recording_tools
from browsercontrol.tools.sessions import register_session_tools
from browsercontrol.tools.waiting import register_waiting_tools


async def _tool(
    register: Callable[[FastMCP], None], module: str, name: str, manager: MagicMock
) -> Any:
    mcp = FastMCP("test")
    register(mcp)
    tool = await mcp.get_tool(name)
    assert tool is not None
    patcher = patch(f"browsercontrol.tools.{module}.browser", manager)
    patcher.start()
    return tool.fn, patcher


@pytest.fixture
def use(mock_browser_manager: MagicMock) -> Any:
    patchers: list[Any] = []

    async def get(register: Callable[[FastMCP], None], module: str, name: str) -> Any:
        fn, patcher = await _tool(register, module, name, mock_browser_manager)
        patchers.append(patcher)
        return fn

    yield get
    for patcher in patchers:
        patcher.stop()


class TestClick:
    @pytest.mark.parametrize(
        "kwargs",
        [{}, {"element_id": 1, "x": 5, "y": 5}, {"x": 5}, {"y": 5}, {"element_id": 1, "x": 5}],
    )
    async def test_needs_an_element_or_a_point(self, use: Any, kwargs: dict[str, Any]) -> None:
        click = await use(register_interaction_tools, "interaction", "click")
        with pytest.raises(ValueError, match="either element_id, or both x and y"):
            await click(**kwargs)

    async def test_point_click_passes_button_and_count(
        self, use: Any, mock_browser_manager: MagicMock, mock_page: MagicMock
    ) -> None:
        mock_page.mouse.click = AsyncMock()
        click = await use(register_interaction_tools, "interaction", "click")
        await click(x=10, y=20, button="right", count=2)
        mock_page.mouse.click.assert_awaited_once_with(10, 20, button="right", click_count=2)

    async def test_double_click_by_element(
        self, use: Any, mock_browser_manager: MagicMock, sample_element_map: dict[int, Any]
    ) -> None:
        locator = MagicMock()
        locator.is_disabled = AsyncMock(return_value=False)
        locator.click = AsyncMock()
        mock_browser_manager.resolve_element = AsyncMock(return_value=locator)
        click = await use(register_interaction_tools, "interaction", "click")
        text, _ = await click(element_id=1, count=2)
        assert text.startswith("Double-clicked element 1")
        assert locator.click.await_args.kwargs["click_count"] == 2


class TestWaitFor:
    async def test_seconds_cannot_be_combined_with_a_condition(self, use: Any) -> None:
        wait_for = await use(register_waiting_tools, "waiting", "wait_for")
        with pytest.raises(RuntimeError, match="plain pause"):
            await wait_for(seconds=1, text="Done")


class TestGetPageContent:
    async def test_text_needs_an_element(self, use: Any) -> None:
        read = await use(register_content_tools, "content", "get_page_content")
        assert "needs element_id" in await read(format="text")

    async def test_info(self, use: Any, mock_page: MagicMock) -> None:
        mock_page.url = "https://example.com/"
        mock_page.title = AsyncMock(return_value="Example")
        read = await use(register_content_tools, "content", "get_page_content")
        assert await read(format="info") == "Title: Example\nURL: https://example.com/"


class TestRunJavascript:
    async def test_objects_come_back_as_json(self, use: Any, mock_page: MagicMock) -> None:
        mock_page.evaluate = AsyncMock(return_value={"a": [1, True]})
        run = await use(register_content_tools, "content", "run_javascript")
        text, _ = await run(script="({a: [1, true]})")
        assert text.startswith('Result: {\n  "a": [\n    1,\n    true\n  ]\n}')

    async def test_js_error_is_reported_as_text(self, use: Any, mock_page: MagicMock) -> None:
        mock_page.evaluate = AsyncMock(side_effect=PlaywrightError("ReferenceError: x\n  at y"))
        run = await use(register_content_tools, "content", "run_javascript")
        text, _ = await run(script="x")
        assert text.startswith("JavaScript error: ReferenceError: x\n\n")


class TestExtract:
    async def test_schema_kind_needs_a_schema(self, use: Any) -> None:
        extract = await use(register_extract_tools, "extract", "extract")
        with pytest.raises(ValueError, match="needs a schema"):
            await extract()

    async def test_links_kind(self, use: Any, mock_page: MagicMock) -> None:
        mock_page.evaluate = AsyncMock(
            return_value=[{"text": "Docs", "href": "https://a.test/docs", "visible": True}]
        )
        extract = await use(register_extract_tools, "extract", "extract")
        assert (await extract(kind="links")).startswith("1 link(s), showing 1:")


class TestDevtools:
    async def test_console_logs_include_page_errors(
        self, use: Any, mock_browser_manager: MagicMock
    ) -> None:
        mock_browser_manager.get_page_errors.return_value = [{"message": "boom"}]
        logs = await use(register_devtools, "devtools", "get_console_logs")
        text = await logs()
        assert text.startswith("Console Logs:\nNo console logs captured.")
        assert "Page Errors:" in text and "boom" in text
        assert (await logs(errors_only=True)).startswith("Page Errors:")

    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [
            ({"action": "set", "value": "v"}, "needs name"),
            ({"action": "delete"}, "needs name"),
            ({"action": "set", "name": "n"}, "needs value"),
        ],
    )
    async def test_cookie_arguments(self, use: Any, kwargs: dict[str, Any], message: str) -> None:
        cookies = await use(register_devtools, "devtools", "cookies")
        with pytest.raises(ValueError, match=message):
            await cookies(**kwargs)

    async def test_storage_set_needs_key_and_value(self, use: Any) -> None:
        storage = await use(register_devtools, "devtools", "storage")
        with pytest.raises(ValueError, match="needs key and value"):
            await storage(action="set", key="k")


class TestEmulate:
    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [
            ({"reset": True, "timezone": "UTC"}, "don't combine"),
            ({"width": 800}, "width and height together"),
            ({"latitude": 1.0}, "latitude and longitude together"),
        ],
    )
    async def test_bad_combinations(self, use: Any, kwargs: dict[str, Any], message: str) -> None:
        emulate = await use(register_emulation_tools, "emulate", "emulate")
        with pytest.raises(RuntimeError, match=message):
            await emulate(**kwargs)

    async def test_no_options_reports_the_active_emulation(
        self, use: Any, mock_browser_manager: MagicMock
    ) -> None:
        mock_browser_manager.session.emulation = {}
        emulate = await use(register_emulation_tools, "emulate", "emulate")
        assert await emulate() == "No emulation is active."
        mock_browser_manager.session.emulation = {"timezone": "Asia/Tokyo"}
        assert await emulate() == "Active emulation:\n  timezone: Asia/Tokyo"

    async def test_text_only_settings_skip_the_screenshot(
        self, use: Any, mock_browser_manager: MagicMock, mock_page: MagicMock
    ) -> None:
        mock_browser_manager.session.emulation = {}
        mock_page.context.pages = []
        emulate = await use(register_emulation_tools, "emulate", "emulate")
        assert await emulate(timezone="UTC") == "Timezone set to UTC."
        mock_browser_manager.screenshot_with_som.assert_not_awaited()


class TestOtherDispatchers:
    async def test_mock_route_needs_a_pattern(self, use: Any) -> None:
        mock_route = await use(register_network_tools, "network", "mock_route")
        with pytest.raises(ValueError, match="needs url_pattern"):
            await mock_route()

    @pytest.mark.parametrize("action", ["create", "switch", "close", "save_auth"])
    async def test_session_actions_need_a_name(self, use: Any, action: str) -> None:
        session = await use(register_session_tools, "sessions", "session")
        with pytest.raises(ValueError, match="needs name"):
            await session(action=action)

    async def test_recording_defaults_to_list(self, use: Any, tmp_path: Any) -> None:
        recording = await use(register_recording_tools, "recording", "recording")
        with patch("browsercontrol.tools.recording.config") as config:
            config.recordings_dir = tmp_path
            assert "No recordings" in await recording()
