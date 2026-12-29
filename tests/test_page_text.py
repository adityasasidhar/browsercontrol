"""The visible text a result carries besides the element list."""

from collections.abc import AsyncIterator
from typing import Any

import pytest

from browsercontrol.browser import BrowserManager
from browsercontrol.page_text import MAX_CHARS, format_text, new_lines
from browsercontrol.tools._actions import drag_steps
from browsercontrol.tools._summary import get_screenshot_with_summary


def test_only_new_lines_are_reported() -> None:
    assert new_lines(None, ["a", "b"]) == ["a", "b"]
    assert new_lines(["a", "b"], ["b", "c", "a"]) == ["c"]


def test_text_is_labelled_and_capped() -> None:
    assert format_text([], 100, first=True) == ""
    assert format_text(["Hello"], 100, first=True) == "Text on the page:\n  Hello"
    assert format_text(["Hello"], 100, first=False) == "New text on the page:\n  Hello"
    capped = format_text(["x" * 500, "y" * 500, "z"], MAX_CHARS, first=True)
    assert "y" * 100 + "…" in capped
    assert "y" * 101 not in capped and "z" not in capped
    assert 'get_page_content(format="text")' in capped


@pytest.mark.parametrize(("distance", "steps"), [(0, 12), (60, 12), (143, 29), (5000, 100)])
def test_longer_drags_make_more_moves(distance: float, steps: int) -> None:
    assert drag_steps(distance) == steps


PAGE = """<body style="font:14px Arial">
<div id="query">Enter <b>04/21/2016</b> as the date and <a href="#x">read this</a> first.</div>
<nav><a href="#a">Home</a> <a href="#b">Shop</a></nav>
<button onclick="out.textContent = 'Saved at noon'">Save</button>
<p id="out"></p>
<p style="display:none">hidden one</p><p style="opacity:0">hidden two</p>
<div style="position:relative"><p>covered up</p>
  <div style="position:absolute;inset:0;background:#fff"></div></div>
<select><option>Choice text</option></select><textarea>draft text</textarea>
<my-card></my-card>
<svg width="100" height="20"><text x="0" y="15">Chart label</text></svg>
<table><tr><td>Total</td><td>$12</td></tr></table>
<p style="margin-top:3000px">Far below</p>
<script>
  const secret = "script text";
  const root = document.querySelector('my-card').attachShadow({mode: 'open'});
  root.innerHTML = '<style>p { color: red }</style><p>In the shadow</p>';
</script>"""


@pytest.fixture
async def manager(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[BrowserManager]:
    monkeypatch.setattr("browsercontrol.browser.config.user_data_dir", tmp_path / "profile")
    monkeypatch.setattr("browsercontrol.browser.config.headless", True)
    manager = BrowserManager()
    try:
        await manager.start()
    except Exception as e:
        pytest.skip(f"browser unavailable: {e}")
    try:
        await manager.page.set_content(PAGE)
        yield manager
    finally:
        await manager.stop()


@pytest.mark.browser
async def test_results_quote_visible_text_once(manager: BrowserManager) -> None:
    _, first = await get_screenshot_with_summary(manager)
    text = first.split("Text on the page:\n")[1].splitlines()
    assert text == [
        "  Enter 04/21/2016 as the date and read this first.",
        "  In the shadow",
        "  Chart label",
        "  Total $12",
    ]

    _, again = await get_screenshot_with_summary(manager)
    assert "ext on the page" not in again

    await manager.page.click("button")
    _, changed = await get_screenshot_with_summary(manager)
    assert changed.endswith("New text on the page:\n  Saved at noon")

    _, asked = await get_screenshot_with_summary(manager, force_image=True)
    assert "04/21/2016" in asked and "Saved at noon" in asked

    await manager.page.goto("about:blank")
    await manager.page.set_content("<p>Saved at noon</p>")
    _, other = await get_screenshot_with_summary(manager)
    assert other.endswith("Text on the page:\n  Saved at noon")
