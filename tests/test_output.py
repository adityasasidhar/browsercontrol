"""Response modes, image encoding, and toolsets: what each tool result costs the agent."""

from io import BytesIO
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastmcp import Client, FastMCP
from fastmcp.utilities.types import Image
from PIL import Image as PILImage

from browsercontrol.browser import BrowserManager
from browsercontrol.config import CORE_TOOLSETS, TOOLSETS, Config, parse_toolsets
from browsercontrol.output import diff_elements, render, wants_image
from browsercontrol.tools._summary import ImageOmissionMiddleware, get_screenshot_with_summary


def _png(width: int = 1280, height: int = 720) -> bytes:
    out = BytesIO()
    PILImage.new("RGB", (width, height), "white").save(out, format="PNG")
    return out.getvalue()


def _elem(tag: str, text: str, x: float = 10, y: float = 10) -> dict[str, object]:
    return {"tag": tag, "type": tag, "text": text, "x": x, "y": y, "width": 50, "height": 20}


# ----- rendering ---------------------------------------------------------


@pytest.mark.parametrize(
    ("image_format", "magic"),
    [("png", b"\x89PNG"), ("jpeg", b"\xff\xd8"), ("webp", b"RIFF")],
)
def test_render_encodes_each_format(image_format: str, magic: bytes) -> None:
    data, scale = render(
        _png(), {1: _elem("button", "Go")}, image_format=image_format, quality=80, max_width=0
    )
    assert data.startswith(magic)
    assert scale == 1.0


def test_render_downscales_and_reports_scale() -> None:
    data, scale = render(
        _png(1280, 720), {1: _elem("a", "x")}, image_format="png", quality=80, max_width=640
    )
    assert scale == 0.5
    assert PILImage.open(BytesIO(data)).size == (640, 360)


def test_render_never_upscales() -> None:
    data, scale = render(_png(800, 600), {}, image_format="png", quality=80, max_width=1600)
    assert scale == 1.0
    assert PILImage.open(BytesIO(data)).size == (800, 600)


def test_render_shrinks_a_long_page_to_fit_webp() -> None:
    # WebP cannot encode a side over 16383 px; a long full-page screenshot used to fail.
    data, scale = render(_png(1280, 30000), {}, image_format="webp", quality=80, max_width=1024)
    assert data.startswith(b"RIFF")
    assert PILImage.open(BytesIO(data)).size == (699, 16383)
    assert scale == 16383 / 30000


def test_render_keeps_a_long_page_whole_in_png() -> None:
    data, scale = render(_png(1280, 30000), {}, image_format="png", quality=80, max_width=1024)
    assert PILImage.open(BytesIO(data)).size == (1024, 24000)
    assert scale == 0.8


def test_jpeg_is_smaller_than_png_for_a_busy_page() -> None:
    img = PILImage.effect_noise((1280, 720), 64).convert("RGB")
    out = BytesIO()
    img.save(out, format="PNG")
    png, _ = render(out.getvalue(), {}, image_format="png", quality=80, max_width=0)
    jpeg, _ = render(out.getvalue(), {}, image_format="jpeg", quality=80, max_width=0)
    assert len(jpeg) < len(png)


# ----- diffing -----------------------------------------------------------


def test_diff_compares_stable_ids() -> None:
    previous = {1: _elem("a", "Home"), 2: _elem("button", "Save")}
    current = {1: _elem("a", "Home"), 3: _elem("a", "New")}
    added, removed = diff_elements(previous, current)
    assert added == {3}
    assert removed == ["[2] button - Save"]


def test_wants_image_by_mode() -> None:
    same = {1: _elem("a", "Home")}
    assert wants_image("image", same, same, "u", "u")
    assert not wants_image("text", None, same, None, "u")
    assert not wants_image("none", None, same, None, "u")
    # diff: first look, new URL, and big changes send an image; small changes do not.
    assert wants_image("diff", None, same, None, "u")
    assert wants_image("diff", same, same, "u", "v")
    assert not wants_image("diff", same, same, "u", "u")
    many = {i: _elem("a", f"item {i}") for i in range(1, 11)}
    one_more = {**many, 11: _elem("a", "extra")}
    assert not wants_image("diff", many, one_more, "u", "u")
    assert wants_image("diff", many, {12: _elem("a", "other")}, "u", "u")


# ----- config ------------------------------------------------------------


def test_parse_toolsets() -> None:
    assert parse_toolsets("") == set(TOOLSETS)
    assert parse_toolsets("all") == set(TOOLSETS)
    assert parse_toolsets("core") == set(CORE_TOOLSETS)
    assert parse_toolsets(" core , DevTools ") == {*CORE_TOOLSETS, "devtools"}
    assert parse_toolsets("forms,nope") == {"forms"}
    # Nothing valid falls back to everything rather than an empty server.
    assert parse_toolsets("nope") == set(TOOLSETS)


def test_config_reads_output_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BROWSER_RESPONSE_MODE", "DIFF")
    monkeypatch.setenv("BROWSER_IMAGE_FORMAT", "webp")
    monkeypatch.setenv("BROWSER_IMAGE_QUALITY", "500")
    monkeypatch.setenv("BROWSER_IMAGE_MAX_WIDTH", "960")
    monkeypatch.setenv("BROWSER_TOOLSETS", "core")
    cfg = Config.from_env()
    assert (cfg.response_mode, cfg.image_format) == ("diff", "webp")
    assert (cfg.image_quality, cfg.image_max_width) == (100, 960)
    assert cfg.toolsets == set(CORE_TOOLSETS)


def test_config_ignores_bad_choices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BROWSER_RESPONSE_MODE", "video")
    monkeypatch.setenv("BROWSER_IMAGE_FORMAT", "gif")
    cfg = Config.from_env()
    assert (cfg.response_mode, cfg.image_format) == ("image", "webp")


def test_config_image_defaults_save_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("BROWSER_IMAGE_FORMAT", "BROWSER_IMAGE_QUALITY", "BROWSER_IMAGE_MAX_WIDTH"):
        monkeypatch.delenv(name, raising=False)
    cfg = Config.from_env()
    assert (cfg.image_format, cfg.image_quality, cfg.image_max_width) == ("webp", 80, 1024)


def test_config_restores_full_size_png(monkeypatch: pytest.MonkeyPatch) -> None:
    # The settings the changelog gives to get the old full-size PNG screenshots back.
    monkeypatch.setenv("BROWSER_IMAGE_FORMAT", "png")
    monkeypatch.setenv("BROWSER_IMAGE_MAX_WIDTH", "0")
    cfg = Config.from_env()
    assert (cfg.image_format, cfg.image_max_width) == ("png", 0)


# ----- the manager -------------------------------------------------------


def _manager(page: MagicMock) -> BrowserManager:
    mgr = BrowserManager()
    mgr._started = True
    mgr._context = AsyncMock()
    mgr._context.pages = [page]
    mgr._page = page
    return mgr


@pytest.mark.asyncio
async def test_text_mode_skips_the_screenshot(mock_page: MagicMock) -> None:
    mgr = _manager(mock_page)
    mgr.session.response_mode = "text"
    with patch(
        "browsercontrol.browser.collect_elements",
        AsyncMock(return_value=([_elem("a", "x")], "main")),
    ):
        data, elem_map = await mgr.screenshot_with_som()
    assert data == b""
    assert list(elem_map) == [1]
    mock_page.screenshot.assert_not_awaited()


@pytest.mark.asyncio
async def test_force_image_overrides_the_mode(mock_page: MagicMock) -> None:
    mgr = _manager(mock_page)
    mgr.session.response_mode = "none"
    mock_page.screenshot.return_value = _png()
    with patch("browsercontrol.browser.collect_elements", AsyncMock(return_value=([], "main"))):
        data, _ = await mgr.screenshot_with_som(force_image=True)
    assert data.startswith(b"RIFF")  # WebP, the default format


@pytest.mark.asyncio
async def test_diff_mode_sends_an_image_only_when_the_page_changed(mock_page: MagicMock) -> None:
    mgr = _manager(mock_page)
    mgr.session.response_mode = "diff"
    mock_page.screenshot.return_value = _png()
    elements = [
        {**_elem("a", "Home"), "_key": "k1"},
        {**_elem("button", "Save", y=100), "_key": "k2"},
    ]
    with patch(
        "browsercontrol.browser.collect_elements",
        AsyncMock(side_effect=lambda *_: ([dict(e) for e in elements], "main")),
    ):
        first, _ = await mgr.screenshot_with_som()
        second, _ = await mgr.screenshot_with_som()
        mock_page.url = "https://example.com/other"
        third, _ = await mgr.screenshot_with_som()
    assert first and not second and third


@pytest.mark.asyncio
async def test_elements_are_numbered_in_reading_order(mock_page: MagicMock) -> None:
    mgr = _manager(mock_page)
    mgr.session.response_mode = "text"
    elements = [_elem("a", "bottom", y=300), _elem("a", "right", x=400), _elem("a", "left")]
    with patch(
        "browsercontrol.browser.collect_elements", AsyncMock(return_value=(elements, "main"))
    ):
        _, elem_map = await mgr.screenshot_with_som()
    assert [e["text"] for e in elem_map.values()] == ["left", "right", "bottom"]


@pytest.mark.asyncio
async def test_downscaling_records_the_scale(mock_page: MagicMock) -> None:
    mgr = _manager(mock_page)
    mock_page.screenshot.return_value = _png(1280, 720)
    with (
        patch("browsercontrol.browser.collect_elements", AsyncMock(return_value=([], "main"))),
        patch("browsercontrol.browser.config.image_max_width", 640),
    ):
        await mgr.screenshot_with_som()
    assert mgr.image_scale == 0.5


def test_response_mode_falls_back_to_config(mock_page: MagicMock) -> None:
    mgr = _manager(mock_page)
    with patch("browsercontrol.browser.config.response_mode", "text"):
        assert mgr.response_mode == "text"
        mgr.session.response_mode = "diff"
        assert mgr.response_mode == "diff"


# ----- summaries and the middleware ---------------------------------------


@pytest.mark.asyncio
async def test_text_summary_lists_elements_without_an_image(
    mock_browser_manager: MagicMock,
) -> None:
    mock_browser_manager.response_mode = "text"
    mock_browser_manager.screenshot_with_som = AsyncMock(
        return_value=(b"", {1: _elem("button", "Save")})
    )
    _, summary = await get_screenshot_with_summary(mock_browser_manager)
    assert "No screenshot (response mode 'text')" in summary
    assert "Page: https://example.com" in summary
    assert "[1] button - Save" in summary


@pytest.mark.asyncio
async def test_diff_summary_lists_only_changes(mock_browser_manager: MagicMock) -> None:
    mock_browser_manager.response_mode = "diff"
    mock_browser_manager.shown_element_map = MagicMock(
        return_value={1: _elem("a", "Home"), 2: _elem("a", "Old")}
    )
    mock_browser_manager.screenshot_with_som = AsyncMock(
        return_value=(b"", {1: _elem("a", "Home"), 3: _elem("a", "New")})
    )
    _, summary = await get_screenshot_with_summary(mock_browser_manager)
    assert "2 interactive elements: 1 new, 1 gone, 1 unchanged (same IDs as before)." in summary
    assert "+ [3] a - New" in summary
    assert "- [2] a - Old" in summary
    assert "Home" not in summary


@pytest.mark.asyncio
async def test_none_summary_is_a_count(mock_browser_manager: MagicMock) -> None:
    mock_browser_manager.response_mode = "none"
    mock_browser_manager.screenshot_with_som = AsyncMock(return_value=(b"", {1: _elem("a", "x")}))
    _, summary = await get_screenshot_with_summary(mock_browser_manager)
    assert summary.startswith("Found 1 interactive elements. No screenshot or element list")
    assert "[1]" not in summary


@pytest.mark.asyncio
@pytest.mark.parametrize(("data", "images"), [(b"", 0), (b"real-image", 1)])
async def test_middleware_drops_only_skipped_images(
    mock_browser_manager: MagicMock, data: bytes, images: int
) -> None:
    mock_browser_manager.response_mode = "text"
    mock_browser_manager.screenshot_with_som = AsyncMock(return_value=(data, {}))
    server = FastMCP("test")
    server.add_middleware(ImageOmissionMiddleware())

    @server.tool()
    async def look() -> tuple[str, Image]:
        image, summary = await get_screenshot_with_summary(mock_browser_manager)
        return summary, image

    async with Client(server) as client:
        result = await client.call_tool("look", {})
    kinds = [block.type for block in result.content]
    assert kinds.count("image") == images
    assert "text" in kinds


# ----- tools ---------------------------------------------------------------


@pytest.fixture
def content_tools(mock_browser_manager: MagicMock):  # type: ignore[no-untyped-def]
    from browsercontrol.tools.content import register_content_tools

    server = FastMCP("test")
    register_content_tools(server)
    with patch("browsercontrol.tools.content.browser", mock_browser_manager):
        yield server


@pytest.mark.asyncio
async def test_set_response_mode(content_tools: FastMCP, mock_browser_manager: MagicMock) -> None:
    tool = await content_tools.get_tool("set_response_mode")
    assert tool is not None
    assert await tool.fn(mode=" Diff ") == "Response mode set to diff."  # type: ignore[attr-defined]
    assert mock_browser_manager.session.response_mode == "diff"
    result = await tool.fn(mode="default")  # type: ignore[attr-defined]
    assert result.startswith("Response mode reset")
    assert mock_browser_manager.session.response_mode is None


@pytest.mark.asyncio
async def test_set_response_mode_rejects_unknown(
    content_tools: FastMCP, mock_browser_manager: MagicMock
) -> None:
    mock_browser_manager.session.response_mode = "text"
    tool = await content_tools.get_tool("set_response_mode")
    assert tool is not None
    result = await tool.fn(mode="video")  # type: ignore[attr-defined]
    assert result.startswith("Error: unknown mode 'video'")
    assert mock_browser_manager.session.response_mode == "text"


@pytest.mark.asyncio
async def test_screenshot_tool_always_takes_an_image(
    content_tools: FastMCP, mock_browser_manager: MagicMock
) -> None:
    tool = await content_tools.get_tool("screenshot")
    assert tool is not None
    await tool.fn()  # type: ignore[attr-defined]
    mock_browser_manager.screenshot_with_som.assert_awaited_once()
    assert mock_browser_manager.screenshot_with_som.await_args.kwargs["force_image"] is True


@pytest.mark.asyncio
async def test_click_at_maps_image_pixels_back_to_the_page(
    mock_browser_manager: MagicMock, mock_page: MagicMock
) -> None:
    from browsercontrol.tools.interaction import register_interaction_tools

    server = FastMCP("test")
    register_interaction_tools(server)
    mock_browser_manager.image_scale = 0.5
    with patch("browsercontrol.tools.interaction.browser", mock_browser_manager):
        tool = await server.get_tool("click")
        assert tool is not None
        await tool.fn(x=100, y=50)  # type: ignore[attr-defined]
    mock_page.mouse.click.assert_awaited_once_with(200, 100)


@pytest.mark.asyncio
async def test_failed_capture_is_retried_with_an_image(mock_page: MagicMock) -> None:
    """A capture that fails must not become the diff baseline."""
    mgr = _manager(mock_page)
    mgr.session.response_mode = "diff"
    elements = [{**_elem("a", "Home"), "_key": "k1"}]
    mock_page.screenshot.side_effect = [RuntimeError("capture failed"), _png()]
    with patch(
        "browsercontrol.browser.collect_elements",
        AsyncMock(side_effect=lambda *_: ([dict(e) for e in elements], "main")),
    ):
        with pytest.raises(RuntimeError):
            await mgr.screenshot_with_som()
        data, _ = await mgr.screenshot_with_som()
    assert data.startswith(b"RIFF")  # WebP, the default format


@pytest.mark.asyncio
async def test_screenshots_are_taken_in_css_pixels(mock_page: MagicMock) -> None:
    """Marks and click_at use CSS pixels, so a 2x device must not double the image."""
    mgr = _manager(mock_page)
    mock_page.screenshot.return_value = _png()
    with patch("browsercontrol.browser.collect_elements", AsyncMock(return_value=([], "main"))):
        await mgr.screenshot_with_som()
    assert mock_page.screenshot.await_args.kwargs["scale"] == "css"


@pytest.mark.asyncio
async def test_scale_goes_to_the_session_that_took_the_screenshot(mock_page: MagicMock) -> None:
    from browsercontrol.session import Session

    mgr = _manager(mock_page)
    capturing = mgr.session
    other = Session("other")
    mock_page.screenshot.return_value = _png(1280, 720)

    async def switch_during_capture(**_: object) -> bytes:
        mgr._sessions["other"] = other
        mgr.bind("other")
        return _png(1280, 720)

    mock_page.screenshot.side_effect = switch_during_capture
    with (
        patch("browsercontrol.browser.collect_elements", AsyncMock(return_value=([], "main"))),
        patch("browsercontrol.browser.config.image_max_width", 640),
    ):
        await mgr.screenshot_with_som()
    assert capturing.image_scale == 0.5
    assert other.image_scale == 1.0
