"""scroll and act's scroll step against real layouts, on Chromium or Firefox.

Which box moves depends on the browser's own layout and hit-testing, so mocks cannot check it.
Skips when no browser is available, like test_som_real_browser.py.
"""

from typing import Any

import pytest
from fastmcp import FastMCP

from browsercontrol.browser import BrowserManager
from tests.test_features_real_browser import call, manager, tools
from tests.test_som_real_browser import _browser_available

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(not _browser_available(), reason="selected browser is unavailable"),
]

TALL = '<div style="height:5000px">tall</div>'

# An app shell: the page itself never scrolls, the main column does.
APP_SHELL = f"""<!doctype html><style>html,body{{margin:0;height:100%;overflow:hidden}}</style>
<div style="display:flex;height:100vh"><nav style="width:200px">nav</nav>
<main id="box" style="flex:1;overflow:auto">{TALL}</main></div>"""

# The same shell inside a page that also scrolls by a few pixels.
APP_SHELL_WITH_SLACK = f"""<!doctype html><style>body{{margin:8px}}</style>
<main id="box" style="height:100vh;overflow:auto">{TALL}</main>"""

# <html> is clipped and <body> is the scroller, a common reset for full-height apps.
BODY_SCROLLER = f"""<!doctype html><style>html{{height:100%;overflow:hidden}}
body{{margin:0;height:100%;overflow:auto}}</style>{TALL}"""

SHADOW_SHELL = """<!doctype html><style>html,body{margin:0;height:100%;overflow:hidden}</style>
<div id="host" style="height:100vh"></div><script>
document.getElementById('host').attachShadow({mode: 'open'}).innerHTML =
  '<div id="box" style="height:100vh;overflow:auto"><div style="height:5000px">tall</div></div>';
</script>"""

# A small scrollable panel in the middle of an ordinary long page.
PANEL = (
    '<div id="box" {attrs} style="position:fixed;left:440px;top:260px;width:400px;height:200px;'
    f'overflow:auto;background:#eee">{TALL}</div>'
)
LONG_PAGE_WITH_PANEL = f"<!doctype html>{PANEL.replace('{attrs}', '')}{TALL}"
LONG_PAGE_WITH_DIALOG = (
    f"<!doctype html>{PANEL.replace('{attrs}', 'role=dialog aria-modal=true')}{TALL}"
)

POSITIONS_JS = """() => {
    const host = document.getElementById('host');
    const box = (host ? host.shadowRoot : document).getElementById('box');
    return {page: Math.round(window.scrollY), body: document.body.scrollTop,
            box: box ? Math.round(box.scrollTop) : 0};
}"""


async def _positions(manager: BrowserManager) -> dict[str, int]:
    result: dict[str, int] = await manager.page.evaluate(POSITIONS_JS)
    return result


@pytest.mark.parametrize(
    ("html", "moved"),
    [
        (APP_SHELL, "box"),
        (APP_SHELL_WITH_SLACK, "box"),
        (SHADOW_SHELL, "box"),
        (LONG_PAGE_WITH_DIALOG, "box"),
        (BODY_SCROLLER, "body"),
        (LONG_PAGE_WITH_PANEL, "page"),
        (f"<!doctype html>{TALL}", "page"),
    ],
    ids=["app-shell", "slack", "shadow", "dialog", "body", "small-panel", "plain"],
)
async def test_scroll_moves_what_a_reader_would_scroll(
    tools: FastMCP, manager: BrowserManager, html: str, moved: str
) -> None:
    await manager.page.set_content(html)
    text, _ = await call(tools, "scroll", direction="down", amount="medium")
    assert text.startswith("Scrolled down by 400px")
    assert await _positions(manager) == {"page": 0, "body": 0, "box": 0} | {moved: 400}

    text, _ = await call(tools, "act", steps=[{"action": "scroll", "amount": "small"}])
    assert "ok: scrolled down by 100px" in text
    assert (await _positions(manager))[moved] == 500

    text, _ = await call(tools, "scroll", amount="bottom")
    assert text.startswith("Scrolled to bottom")
    assert (await _positions(manager))[moved] > 4000

    text, _ = await call(tools, "scroll", amount="top")
    assert text.startswith("Scrolled to top")
    assert (await _positions(manager))[moved] == 0


async def test_scroll_says_so_when_nothing_moved(tools: FastMCP, manager: BrowserManager) -> None:
    await manager.page.set_content("<!doctype html><p>short page</p>")
    text, _ = await call(tools, "scroll", direction="down")
    assert text.startswith("Did not scroll down")
    text, _ = await call(tools, "scroll", amount="bottom")
    assert text.startswith("Did not scroll to the bottom")
    text, _ = await call(tools, "act", steps=[{"action": "scroll"}])
    assert "ok: did not scroll down" in text


async def test_scroll_reports_the_distance_actually_covered(
    tools: FastMCP, manager: BrowserManager
) -> None:
    height = await manager.page.evaluate("window.innerHeight")
    await manager.page.set_content(
        "<!doctype html><style>body{margin:0;scroll-behavior:smooth}</style>"
        f'<div style="height:{height + 150}px">a bit taller than the window</div>'
    )
    text, _ = await call(tools, "scroll", direction="down", amount="large")
    assert text.startswith("Scrolled down by 150px, to the end")


async def test_scroll_sideways_in_an_inner_box(tools: FastMCP, manager: BrowserManager) -> None:
    wide = APP_SHELL.replace("height:5000px", "width:5000px;height:50px")
    await manager.page.set_content(wide)
    left: Any = "document.getElementById('box').scrollLeft"
    await call(tools, "scroll", direction="right", amount="small")
    assert await manager.page.evaluate(left) == 100
    await call(tools, "scroll", direction="left", amount="small")
    assert await manager.page.evaluate(left) == 0
