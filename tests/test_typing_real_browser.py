"""type_text and act's type step in a real browser: which fields take text, and what is echoed.

Skips when no browser is available, like test_som_real_browser.py.
"""

import pytest
from fastmcp import FastMCP

from browsercontrol.browser import BrowserManager
from browsercontrol.tools._summary import get_screenshot_with_summary
from tests.test_features_real_browser import call, element_id, manager, tools
from tests.test_som_real_browser import _browser_available

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(not _browser_available(), reason="selected browser is unavailable"),
]

SECRET = 'hunter2-"secret"'
LOGIN_PAGE = """<!doctype html>
<input type="password" aria-label="Password">
<input type="password" aria-label="Locked" readonly>"""

# Like many combobox widgets: the element with the role is a wrapper, and clicking it moves
# focus to the real input inside, which has text already.
WIDGET_PAGE = """<!doctype html>
<div role="combobox" aria-label="City" style="width:300px;padding:20px;border:1px solid"
  onclick="this.firstElementChild.focus()"><input value="old" tabindex="-1"
  style="width:60px;pointer-events:none"></div>
<div role="textbox" aria-label="Dead" tabindex="0" style="width:300px;height:40px">nothing here</div>"""


async def _show(manager: BrowserManager, html: str) -> str:
    """Open ``html`` and return its element list."""
    await manager.page.set_content(html)
    _, summary = await get_screenshot_with_summary(manager)
    return summary


async def test_typed_passwords_are_never_echoed(tools: FastMCP, manager: BrowserManager) -> None:
    summary = await _show(manager, LOGIN_PAGE)
    password, locked = element_id(summary, "Password"), element_id(summary, "Locked")
    value = "document.querySelector('input').value"

    text, _ = await call(tools, "type_text", element_id=password, text=SECRET)
    assert text.startswith(f"Typed {'*' * len(SECRET)} into element {password}")
    assert "hunter2" not in text
    assert await manager.page.evaluate(value) == SECRET

    # A field that refuses the text: Playwright's own error quotes what it was typing.
    with pytest.raises(Exception, match="not editable") as caught:
        await call(tools, "type_text", element_id=locked, text=SECRET)
    assert "hunter2" not in str(caught.value)
    step = {"action": "type", "element_id": locked, "text": SECRET}
    text, _ = await call(tools, "act", steps=[step])
    assert "FAILED (type)" in text and "not editable" in text and "hunter2" not in text


@pytest.mark.parametrize("tool", ["type_text", "act"])
async def test_custom_text_widgets_take_text(
    tools: FastMCP, manager: BrowserManager, tool: str
) -> None:
    summary = await _show(manager, WIDGET_PAGE)
    step = {"element_id": element_id(summary, "City"), "text": "Paris"}
    args = step if tool == "type_text" else {"steps": [{"action": "type", **step}]}
    text, _ = await call(tools, tool, **args)
    assert "yped 'Paris' into" in text
    assert await manager.page.evaluate("document.querySelector('input').value") == "Paris"


async def test_act_says_when_a_widget_took_no_focus(
    tools: FastMCP, manager: BrowserManager
) -> None:
    summary = await _show(manager, WIDGET_PAGE)
    step = {"action": "type", "element_id": element_id(summary, "Dead"), "text": "x"}
    text, _ = await call(tools, "act", steps=[step])
    assert "FAILED (type)" in text and "nothing was typed" in text
