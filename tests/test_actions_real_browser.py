"""Agent mistakes seen in benchmark runs, against a real headless browser.

Each test is a case where a tool used to claim success, wait out a timeout, or act somewhere
other than where the agent pointed.
"""

import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastmcp import FastMCP

from browsercontrol.browser import BrowserManager
from browsercontrol.tools import (
    register_batch_tools,
    register_content_tools,
    register_devtools,
    register_form_tools,
    register_interaction_tools,
    register_navigation_tools,
    register_search_tools,
)

pytestmark = pytest.mark.browser

MODULES = ("batch", "content", "devtools", "forms", "interaction", "navigation", "search")

PAGE = """<body style="margin:0;font:14px Arial">
<style>body > * { position: absolute; margin: 0; user-select: none }</style>
<p style="top:0">Pick the date</p>
<input id="date" type="date" style="left:10px;top:40px">
<input id="time" type="time" style="left:210px;top:40px">
<input id="ro" readonly value="fixed" style="left:410px;top:40px">
<button id="go" style="left:10px;top:100px;width:80px;height:20px"
  onclick="document.title='clicked'">Go</button>
<div id="card" style="left:10px;top:200px;width:80px;height:30px;background:#ccc"
  onmousedown="window.held = true">Card</div>
<div id="slot" style="left:610px;top:400px;width:80px;height:30px;background:#eee"
  onmouseup="if (window.held) document.title='dropped'">Slot</div>
</body>"""


@pytest.fixture
async def manager(tmp_path: Path) -> AsyncIterator[BrowserManager]:
    mgr = BrowserManager()
    with patch("browsercontrol.browser.config.user_data_dir", tmp_path / "profile"):
        await mgr.start()
        try:
            await mgr.page.set_content(PAGE)
            await mgr.screenshot_with_som()
            yield mgr
        finally:
            await mgr.stop()


@pytest.fixture
async def tools(manager: BrowserManager) -> AsyncIterator[FastMCP]:
    mcp = FastMCP("test")
    for register in (
        register_batch_tools,
        register_content_tools,
        register_devtools,
        register_form_tools,
        register_interaction_tools,
        register_navigation_tools,
        register_search_tools,
    ):
        register(mcp)
    patches = [patch(f"browsercontrol.tools.{name}.browser", manager) for name in MODULES]
    for p in patches:
        p.start()
    yield mcp
    for p in patches:
        p.stop()


async def call(mcp: FastMCP, name: str, **kwargs: Any) -> str:
    tool = await mcp.get_tool(name)
    assert tool is not None
    result = await tool.fn(**kwargs)  # type: ignore[attr-defined]
    return str(result[0] if isinstance(result, tuple) else result)


def eid(manager: BrowserManager, dom_id: str) -> int:
    return next(i for i, e in manager.get_element_map().items() if e["id"] == dom_id)


async def test_dates_and_times_are_really_entered(tools: FastMCP, manager: BrowserManager) -> None:
    text = await call(tools, "type_text", element_id=eid(manager, "date"), text="04/21/2015")
    assert text.startswith("Typed '2015-04-21'")
    step = {"action": "type", "element_id": eid(manager, "time"), "text": "11:37 PM"}
    assert "0 failed" in await call(tools, "act", steps=[step])
    assert await manager.page.evaluate("[date.value, time.value]") == ["2015-04-21", "23:37"]

    with pytest.raises(RuntimeError, match="could be 2015-04-05 or 2015-05-04"):
        await call(tools, "type_text", element_id=eid(manager, "date"), text="04/05/2015")
    assert await manager.page.input_value("#date") == "2015-04-21"


async def test_read_only_field_is_refused_at_once(tools: FastMCP, manager: BrowserManager) -> None:
    start = time.monotonic()
    with pytest.raises(RuntimeError, match="is read-only"):
        await call(tools, "type_text", element_id=eid(manager, "ro"), text="x")
    assert time.monotonic() - start < 5


async def test_reported_positions_can_be_clicked(tools: FastMCP, manager: BrowserManager) -> None:
    assert manager.image_scale < 1  # the default 1280 px page on a 1024 px screenshot
    info = await call(tools, "inspect_element", element_id=eid(manager, "go"))
    line = next(row for row in info.splitlines() if "Center on the screenshot" in row)
    x, y = (int(part.split("=")[1]) for part in line.split(": ")[1].split(", "))
    assert 'on <button id="go"> "Go"' in await call(tools, "click", x=x, y=y)
    assert await manager.page.title() == "clicked"

    measured = await call(tools, "run_javascript", script="go.getBoundingClientRect().x")
    assert "multiply them by 0.8" in measured


async def test_drag_by_the_positions_find_gives(tools: FastMCP, manager: BrowserManager) -> None:
    ends = []
    for query in ("Card", "Slot"):
        line = (await call(tools, "find", query=query)).splitlines()[1]
        at = line.split("at x=")[1].split(", not numbered")[0]
        ends.append([int(n) for n in at.split(", y=")])
    (x, y), (to_x, to_y) = ends
    await call(tools, "drag", x=x, y=y, to_x=to_x, to_y=to_y)
    assert await manager.page.title() == "dropped"

    await manager.page.evaluate("document.title = ''; window.held = false")
    step = {"action": "drag", "x": x, "y": y, "to_x": to_x, "to_y": to_y}
    assert "0 failed" in await call(tools, "act", steps=[step])
    assert await manager.page.title() == "dropped"


async def test_covered_element_names_the_cover(tools: FastMCP, manager: BrowserManager) -> None:
    go = eid(manager, "go")
    await manager.page.evaluate(
        """() => {
            const cover = document.createElement('div');
            cover.id = 'cover';
            cover.style.cssText = 'left:0;top:0;width:100%;height:100%;pointer-events:none';
            document.body.append(cover);
        }"""
    )
    with (
        patch("browsercontrol.tools.interaction.ACTION_TIMEOUT_MS", 1500),
        patch("browsercontrol.elements._measure", _measure_then_cover(manager)),
    ):
        text = await call(tools, "click", element_id=go)
    assert "is covered by" in text and 'id="cover"' in text
    assert "Call log" not in text


def _measure_then_cover(manager: BrowserManager) -> Any:
    from browsercontrol import elements

    original = elements._measure

    async def measure(locator: Any) -> Any:
        result = await original(locator)
        await manager.page.evaluate("cover.style.pointerEvents = 'auto'")
        return result

    return measure


async def test_checkbox_the_page_re_renders(tools: FastMCP, manager: BrowserManager) -> None:
    """The page swaps the box for a new, identical one as soon as it is clicked."""
    await manager.page.set_content(
        """<div id="host"><input id="box" type="checkbox"></div><script>
        const swap = checked => {
            host.innerHTML = '<input id="box" type="checkbox">';
            box.checked = checked;
            box.onclick = () => { const now = box.checked; setTimeout(() => swap(now)); };
        };
        swap(false);
        </script>"""
    )
    await manager.screenshot_with_som()
    start = time.monotonic()
    text = await call(tools, "check_checkbox", element_id=eid(manager, "box"))
    assert "checked is now True" in text
    assert await manager.page.is_checked("#box")
    step = {"action": "check", "element_id": eid(manager, "box"), "checked": False}
    assert "0 failed" in await call(tools, "act", steps=[step])
    assert not await manager.page.is_checked("#box")
    assert time.monotonic() - start < 8


async def test_reading_the_page_skips_an_identical_screenshot(
    tools: FastMCP, manager: BrowserManager
) -> None:
    assert "Pick the date" in await call(tools, "get_page_content", format="text")
    assert "No new screenshot" in await call(tools, "run_javascript", script="1 + 1")
    grown = await call(
        tools,
        "run_javascript",
        script="void document.body.append(document.createElement('button'))",
    )
    assert "Found 5 interactive elements" in grown


async def test_act_lists_the_actions_it_knows(tools: FastMCP) -> None:
    text = await call(tools, "act", steps=[{"action": "mouse_down", "x": 1, "y": 1}])
    assert "unknown action 'mouse_down'; use one of: click, " in text


async def test_elements_clickable_only_from_javascript_are_numbered(
    tools: FastMCP, manager: BrowserManager
) -> None:
    await manager.page.goto("about:blank")  # a new document, as every navigation gives
    await manager.page.set_content(
        """<div id="app"><span class="reply">R</span><div id="tile" style="height:30px"></div>
        <button id="save"><span id="icon">Save</span></button>
        <ul id="menu"><li id="one">One</li></ul><p id="plain">Plain</p>
        <div id="prop">Prop</div></div>
        <div id="huge" style="height:500px">Huge</div><script>
        const on = (el, type) => el.addEventListener(type, () => { document.title = el.id; });
        on(app, 'click'); on(document.querySelector('.reply'), 'click'); on(tile, 'mousedown');
        on(icon, 'click'); on(menu, 'click'); on(one, 'pointerdown'); on(huge, 'click');
        plain.addEventListener('mouseover', () => {});
        prop.onclick = () => {};
        </script>"""
    )
    summary = await call(tools, "screenshot")
    # Not #app or #menu (they wrap other targets), #icon (inside a button), #huge, or #plain.
    numbered = [e["id"] or e["className"] for e in manager.get_element_map().values()]
    assert numbered == ["reply", "tile", "save", "one", "prop"]
    assert "div #tile" in summary  # no text, so its id names it
    await call(tools, "click", element_id=eid(manager, "one"))
    assert await manager.page.title() == "app"  # the click bubbled from #one up to #app
    assert await manager.page.evaluate(
        "String(addEventListener).includes('[native code]') && addEventListener.name"
    ) == ("addEventListener")


async def test_scroll_moves_a_panel_when_the_page_cannot(
    tools: FastMCP, manager: BrowserManager
) -> None:
    await manager.page.set_content(
        """<div id="side" style="float:left;width:50px;height:100px;overflow:auto">
        <div style="height:900px"></div></div>
        <div id="list" style="height:200px;overflow-y:scroll"><div style="height:1000px"></div></div>"""
    )
    text = await call(tools, "scroll", amount="medium")
    assert "Scrolled down inside <div> #list (moved 160px)" in text  # not 400: nothing is skipped
    assert await manager.page.evaluate("[side.scrollTop, list.scrollTop]") == [0, 160]
    step = {"action": "scroll", "direction": "down", "amount": 100}
    assert "inside <div> #list (moved 100px)" in await call(tools, "act", steps=[step])

    await manager.page.set_content("<p>Short</p>")
    assert "Nothing on screen can scroll down any further" in await call(tools, "scroll")

    await manager.page.set_content('<div style="height:3000px"></div>')
    assert (await call(tools, "scroll")).startswith("Scrolled down by 400px")
    assert await manager.page.evaluate("scrollY") == 400
    assert (await call(tools, "scroll", direction="bottom")).startswith("Scrolled to bottom")
    end = await manager.page.evaluate("scrollY")
    assert end > 2000
    for step, there in (({"direction": "top"}, 0), ({"amount": "bottom"}, end)):
        report = await call(tools, "act", steps=[{"action": "scroll", **step}])
        assert f"to the {next(iter(step.values()))}" in report
        assert await manager.page.evaluate("scrollY") == there


async def test_find_places_an_item_inside_a_larger_numbered_element(
    tools: FastMCP, manager: BrowserManager
) -> None:
    await manager.page.goto("about:blank")
    await manager.page.set_content(
        """<ul id="list"><li>Alpha</li><li>Beta</li></ul>
        <div id="board" style="height:160px"><p>Gamma</p><p>Delta</p></div><script>
        for (const el of [list, board]) el.addEventListener('mousedown', () => {});</script>"""
    )
    summary = await call(tools, "screenshot")
    assert "ul" not in summary  # a list that listens for its items is not a target itself
    assert "at x=" in (await call(tools, "find", query="Alpha")).splitlines()[1]
    line = (await call(tools, "find", query="Delta")).splitlines()[1]
    assert "at x=" in line and f"inside element [{eid(manager, 'board')}]" in line


SVG_PAGE = """<body style="margin:0">
<svg id="pie" width="600" height="300">
  <style>text { font: 20px Arial }</style>
  <text id="title-5" x="20" y="40" style="cursor:pointer"
    onclick="document.title='seven'">Seven</text>
  <g id="slice" style="cursor:pointer" onclick="document.title='slice'">
    <rect x="200" y="20" width="120" height="60" fill="#ccc"></rect>
    <text x="210" y="55" pointer-events="none">Five <tspan>items</tspan></text>
    <text x="210" y="75" style="display:none">Secret</text>
  </g>
  <circle id="reply" cx="450" cy="50" r="30" style="cursor:pointer"
    onclick="document.title='reply'"><title>Reply</title></circle>
</svg></body>"""


class TestSvgText:
    """Chart and diagram labels: SVG elements have no innerText."""

    @pytest.fixture(autouse=True)
    async def svg_page(self, manager: BrowserManager) -> None:
        await manager.page.set_content(SVG_PAGE)
        await manager.screenshot_with_som()

    async def test_elements_are_listed_by_the_text_drawn_in_them(self, manager: BrowserManager):
        texts = {info["text"] for info in manager.get_element_map().values()}
        assert {"Seven", "Five items", "Reply"} <= texts
        assert not any("Secret" in text or "font" in text for text in texts)

    async def test_find_and_click_name_the_label(self, manager: BrowserManager, tools: FastMCP):
        find = await tools.get_tool("find")
        found = str(await find.fn(query="Seven"))
        number = next(n for n, i in manager.get_element_map().items() if i["text"] == "Seven")
        assert "Seven" in found and str(number) in found
        click = await tools.get_tool("click")
        text, _ = await click.fn(element_id=number)
        assert "Seven" in text and await manager.page.title() == "seven"

    async def test_a_click_at_a_position_says_what_it_hit(self, tools: FastMCP):
        click = await tools.get_tool("click")
        text, _ = await click.fn(x=30, y=27)
        assert '"Seven"' in text
