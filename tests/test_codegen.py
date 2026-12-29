"""Unit tests (no browser) for codegen: describing elements and rendering the action log.

The generated test fails quietly when a line is wrong: the user only finds out
when they run it. So every action kind that a tool logs gets a rendered line
checked here in both languages. The URL matchers are checked in
test_codegen_urls.py, and what each tool logs in test_action_log.py.
"""

import ast
import shutil
import subprocess
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import AsyncMock, MagicMock

import pytest

import browsercontrol
from browsercontrol.browser import BrowserManager
from browsercontrol.codegen import _pick, describe_target, render_test
from browsercontrol.tools.navigation import HISTORY_ACTIONS

ROLE: dict[str, Any] = {"kind": "role", "role": "button", "name": "Go", "frames": []}
LABEL: dict[str, Any] = {"kind": "label", "value": "Country", "frames": []}
BIN: dict[str, Any] = {"kind": "testid", "value": "bin", "frames": []}


def rendered(action: dict[str, Any], language: str = "python") -> list[str]:
    """The lines render_test puts in the test body for one action, without indentation."""
    code = render_test([action], "t", language).splitlines()
    if language == "python":
        start = code.index("def test_t(page: Page) -> None:") + 1
        return [line.removeprefix("    ") for line in code[start:]]
    start = code.index('test("t", async ({ page }) => {') + 1
    assert code[-1] == "});"
    return [line.removeprefix("  ") for line in code[start:-1]]


# kind -> (action, Python lines, TypeScript lines). Every kind a tool logs must be here.
STEPS: dict[str, tuple[dict[str, Any], list[str], list[str]]] = {
    "navigate": (
        {"action": "navigate", "url": "https://x.com/a"},
        ['page.goto("https://x.com/a")'],
        ['await page.goto("https://x.com/a");'],
    ),
    "back": ({"action": "back"}, ["page.go_back()"], ["await page.goBack();"]),
    "forward": ({"action": "forward"}, ["page.go_forward()"], ["await page.goForward();"]),
    "reload": ({"action": "reload"}, ["page.reload()"], ["await page.reload();"]),
    "press": (
        {"action": "press", "key": "Control+A"},
        ['page.keyboard.press("Control+A")'],
        ['await page.keyboard.press("Control+A");'],
    ),
    "scroll": (
        {"action": "scroll", "dx": -100, "dy": 400},
        ["page.mouse.wheel(-100, 400)"],
        ["await page.mouse.wheel(-100, 400);"],
    ),
    "scroll_at": (
        {"action": "scroll_at", "x": 80, "y": 90.5, "dx": 0, "dy": 120},
        ["page.mouse.move(80, 90.5)", "page.mouse.wheel(0, 120)"],
        ["await page.mouse.move(80, 90.5);", "await page.mouse.wheel(0, 120);"],
    ),
    "wait": (
        {"action": "wait", "ms": 1500.0},
        ["page.wait_for_timeout(1500)"],
        ["await page.waitForTimeout(1500);"],
    ),
    "wait_for_text": (
        {"action": "wait_for_text", "text": "Saved"},
        ['expect(page.get_by_text("Saved").filter(visible=True).first).to_be_visible()'],
        ['await expect(page.getByText("Saved").filter({ visible: true }).first()).toBeVisible();'],
    ),
    "dialog": (
        {"action": "dialog", "accept": False, "prompt_text": None},
        ['page.once("dialog", lambda dialog: dialog.dismiss())'],
        ['page.once("dialog", (dialog) => dialog.dismiss());'],
    ),
    "mock": (
        {
            "action": "mock",
            "pattern": "re:/api/\\d+",
            "status": 503,
            "body": '{"error": "down"}',
            "content_type": "application/json",
            "abort": False,
        },
        [
            'page.context.route(re.compile("/api/\\\\d+"), lambda route: route.fulfill(status=503, '
            'body="{\\"error\\": \\"down\\"}", content_type="application/json"))'
        ],
        [
            'await page.context().route(new RegExp("/api/\\\\d+"), (route) => route.fulfill({ status: 503, '
            'body: "{\\"error\\": \\"down\\"}", contentType: "application/json" }));'
        ],
    ),
    "click": (
        {"action": "click", "target": ROLE},
        ['page.get_by_role("button", name="Go", exact=True).click()'],
        ['await page.getByRole("button", { name: "Go", exact: true }).click();'],
    ),
    "fill": (
        {"action": "fill", "target": LABEL, "text": 'say "hi"'},
        ['page.get_by_label("Country", exact=True).fill("say \\"hi\\"")'],
        ['await page.getByLabel("Country", { exact: true }).fill("say \\"hi\\"");'],
    ),
    "hover": (
        {"action": "hover", "target": ROLE},
        ['page.get_by_role("button", name="Go", exact=True).hover()'],
        ['await page.getByRole("button", { name: "Go", exact: true }).hover();'],
    ),
    "select": (
        {"action": "select", "target": LABEL, "option": "ca"},
        ['page.get_by_label("Country", exact=True).select_option("ca")'],
        ['await page.getByLabel("Country", { exact: true }).selectOption("ca");'],
    ),
    "check": (
        {"action": "check", "target": LABEL, "checked": False},
        ['page.get_by_label("Country", exact=True).set_checked(False)'],
        ['await page.getByLabel("Country", { exact: true }).setChecked(false);'],
    ),
    "upload": (
        {"action": "upload", "target": LABEL, "path": "/tmp/report.pdf"},
        ['page.get_by_label("Country", exact=True).set_input_files("/tmp/report.pdf")'],
        ['await page.getByLabel("Country", { exact: true }).setInputFiles("/tmp/report.pdf");'],
    ),
    "drag": (
        {"action": "drag", "target": ROLE, "dest": BIN},
        ['page.get_by_role("button", name="Go", exact=True).drag_to(page.get_by_test_id("bin"))'],
        [
            'await page.getByRole("button", { name: "Go", exact: true })'
            '.dragTo(page.getByTestId("bin"));'
        ],
    ),
    "drag_at": (
        {"action": "drag_at", "x": 10, "y": 20.5, "to_x": 30, "to_y": 40},
        [
            "page.mouse.move(10, 20.5)",
            "page.mouse.down()",
            "page.mouse.move(30, 40, steps=12)",
            "page.mouse.up()",
        ],
        [
            "await page.mouse.move(10, 20.5);",
            "await page.mouse.down();",
            "await page.mouse.move(30, 40, { steps: 12 });",
            "await page.mouse.up();",
        ],
    ),
    "assert_text": (
        {"action": "assert_text", "target": None, "text": "Hi", "present": True},
        ['expect(page.get_by_text("Hi").filter(visible=True).first).to_be_visible()'],
        ['await expect(page.getByText("Hi").filter({ visible: true }).first()).toBeVisible();'],
    ),
    "assert_url": (
        {"action": "assert_url", "pattern": "re:/done$"},
        ['expect(page).to_have_url(re.compile("/done$"))'],
        ['await expect(page).toHaveURL(new RegExp("/done$"));'],
    ),
    "assert_value": (
        {"action": "assert_value", "target": LABEL, "text": "ca"},
        ['expect(page.get_by_label("Country", exact=True)).to_have_value("ca")'],
        ['await expect(page.getByLabel("Country", { exact: true })).toHaveValue("ca");'],
    ),
    "click_at": (
        {"action": "click_at", "x": 412.5, "y": 300.0, "button": "left", "click_count": 1},
        ["page.mouse.click(412.5, 300)"],
        ["await page.mouse.click(412.5, 300);"],
    ),
    "unmock": (
        {"action": "unmock", "pattern": "re:/api/"},
        ['page.context.unroute(re.compile("/api/"))'],
        ['await page.context().unroute(new RegExp("/api/"));'],
    ),
    "tab_new": (
        {"action": "tab_new", "url": "https://x.com/b"},
        ["page = page.context.new_page()", 'page.goto("https://x.com/b")'],
        ["page = await page.context().newPage();", 'await page.goto("https://x.com/b");'],
    ),
    "tab_switch": (
        {"action": "tab_switch", "index": 1},
        ["page = page.context.pages[1]", "page.bring_to_front()"],
        ["page = page.context().pages()[1];", "await page.bringToFront();"],
    ),
    "tab_close": (
        {"action": "tab_close", "index": 2, "active": False},
        ["page.context.pages[2].close()"],
        ["await page.context().pages()[2].close();"],
    ),
    "emulate_viewport": (
        {"action": "emulate_viewport", "width": 390, "height": 664},
        [
            "for tab in page.context.pages:",
            '    tab.set_viewport_size({"width": 390, "height": 664})',
        ],
        [
            "for (const tab of page.context().pages()) {",
            "  await tab.setViewportSize({ width: 390, height: 664 });",
            "}",
        ],
    ),
    "emulate_color_scheme": (
        {"action": "emulate_color_scheme", "scheme": "dark"},
        ["for tab in page.context.pages:", '    tab.emulate_media(color_scheme="dark")'],
        [
            "for (const tab of page.context().pages()) {",
            '  await tab.emulateMedia({ colorScheme: "dark" });',
            "}",
        ],
    ),
    "emulate_geolocation": (
        {"action": "emulate_geolocation", "latitude": 48.85, "longitude": 2.35, "accuracy": 10.0},
        [
            'page.context.grant_permissions(["geolocation"])',
            'page.context.set_geolocation({"latitude": 48.85, "longitude": 2.35, "accuracy": 10})',
        ],
        [
            'await page.context().grantPermissions(["geolocation"]);',
            "await page.context().setGeolocation({ latitude: 48.85, longitude: 2.35, accuracy: 10 });",
        ],
    ),
    "emulate_network": (
        {"action": "emulate_network", "profile": "offline"},
        ["page.context.set_offline(True)"],
        ["await page.context().setOffline(true);"],
    ),
    "emulate_timezone": (
        {"action": "emulate_timezone", "timezone": "Asia/Tokyo"},
        [
            '# emulate(timezone="Asia/Tokyo") is not replayed: set timezone_id when creating the context'
        ],
        [
            '// emulate(timezone="Asia/Tokyo") is not replayed: set timezoneId when creating the context'
        ],
    ),
    "emulate_device": (
        {
            "action": "emulate_device",
            "device": "iPhone 13",
            "viewport": {"width": 390, "height": 664},
        },
        [
            '# emulate(device="iPhone 13") replays the screen size only: the user agent and touch '
            "input need a new context",
            "for tab in page.context.pages:",
            '    tab.set_viewport_size({"width": 390, "height": 664})',
            "page.reload()",
        ],
        [
            '// emulate(device="iPhone 13") replays the screen size only: the user agent and touch '
            "input need a new context",
            "for (const tab of page.context().pages()) {",
            "  await tab.setViewportSize({ width: 390, height: 664 });",
            "}",
            "await page.reload();",
        ],
    ),
    "emulate_reset": (
        {"action": "emulate_reset", "viewport": {"width": 1280, "height": 720}},
        [
            "page.context.clear_permissions()",
            "page.context.set_offline(False)",
            "for tab in page.context.pages:",
            '    tab.set_viewport_size({"width": 1280, "height": 720})',
            '    tab.emulate_media(color_scheme="null")',
            "page.reload()",
        ],
        [
            "await page.context().clearPermissions();",
            "await page.context().setOffline(false);",
            "for (const tab of page.context().pages()) {",
            "  await tab.setViewportSize({ width: 1280, height: 720 });",
            "  await tab.emulateMedia({ colorScheme: null });",
            "}",
            "await page.reload();",
        ],
    ),
}


def _logged_kinds() -> set[str]:
    """Every action kind the package passes to log_action as a literal."""
    kinds: set[str] = set()
    for path in Path(browsercontrol.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "log_action"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                kinds.add(node.args[0].value)
    return kinds


class TestEveryLoggedKind:
    def test_every_logged_kind_has_a_renderer_case(self) -> None:
        # navigate(url="back" | "forward" | "reload") logs the kind through a variable.
        logged = _logged_kinds() | set(HISTORY_ACTIONS)
        assert "click" in logged and "mock" in logged  # the scan finds the tools' calls
        assert logged <= STEPS.keys(), f"no renderer case for {sorted(logged - STEPS.keys())}"

    @pytest.mark.parametrize("kind", sorted(STEPS))
    def test_python(self, kind: str) -> None:
        action, python, _ = STEPS[kind]
        assert rendered(action) == python

    @pytest.mark.parametrize("kind", sorted(STEPS))
    def test_typescript(self, kind: str) -> None:
        action, _, typescript = STEPS[kind]
        assert rendered(action, "typescript") == typescript

    def test_python_with_every_kind_compiles(self) -> None:
        code = render_test([action for action, _, _ in STEPS.values()], "everything")
        compile(code, "generated.py", "exec")
        assert code.startswith('"""Generated by BrowserControl')
        assert "\nimport re\n\nfrom playwright.sync_api import Page, expect\n" in code

    @pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
    def test_typescript_with_every_kind_parses(self, tmp_path: Path) -> None:
        actions = [action for action, _, _ in STEPS.values()]
        actions.append({"action": "fill", "target": {**LABEL, "password": True}, "text": "x"})
        code = render_test(actions, "everything", "typescript")
        stripped = subprocess.run(
            [
                "node",
                "--no-warnings",
                "-e",
                "const m = require('node:module');"
                "if (!m.stripTypeScriptTypes) process.exit(3);"
                "process.stdout.write(m.stripTypeScriptTypes(require('fs').readFileSync(0, 'utf8')))",
            ],
            input=code,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if stripped.returncode == 3:
            pytest.skip("this node cannot strip TypeScript types")
        assert stripped.returncode == 0, stripped.stderr
        module = tmp_path / "generated.mjs"
        module.write_text(stripped.stdout, encoding="utf-8")
        checked = subprocess.run(
            ["node", "--check", str(module)], capture_output=True, text=True, timeout=60
        )
        assert checked.returncode == 0, checked.stderr


class TestSteps:
    def test_press_repeats_for_count(self) -> None:
        action = {"action": "press", "key": "Tab", "count": 3}
        assert rendered(action) == ['page.keyboard.press("Tab")'] * 3

    @pytest.mark.parametrize(
        ("action", "python", "typescript"),
        [
            ({"accept": True}, "dialog.accept()", "dialog.accept()"),
            (
                {"accept": True, "prompt_text": "Bob"},
                'dialog.accept("Bob")',
                'dialog.accept("Bob")',
            ),
            ({"accept": True, "prompt_text": ""}, 'dialog.accept("")', 'dialog.accept("")'),
            ({"accept": False, "prompt_text": "Bob"}, "dialog.dismiss()", "dialog.dismiss()"),
        ],
    )
    def test_dialog_answers(self, action: dict[str, Any], python: str, typescript: str) -> None:
        dialog = {"action": "dialog", **action}
        assert rendered(dialog) == [f'page.once("dialog", lambda dialog: {python})']
        assert rendered(dialog, "typescript") == [f'page.once("dialog", (dialog) => {typescript});']

    def test_mock_abort(self) -> None:
        action = {"action": "mock", "pattern": "re:track", "abort": True}
        assert rendered(action) == [
            'page.context.route(re.compile("track"), lambda route: route.abort())'
        ]
        assert rendered(action, "typescript") == [
            'await page.context().route(new RegExp("track"), (route) => route.abort());'
        ]

    def test_mock_keeps_extra_headers(self) -> None:
        action = {
            "action": "mock",
            "pattern": "re:api",
            "status": 200,
            "body": "[]",
            "content_type": "application/json",
            "headers": {"Access-Control-Allow-Origin": "*"},
            "abort": False,
        }
        assert rendered(action) == [
            'page.context.route(re.compile("api"), lambda route: route.fulfill(status=200, body="[]", '
            'content_type="application/json", headers={"Access-Control-Allow-Origin": "*"}))'
        ]
        assert rendered(action, "typescript") == [
            'await page.context().route(new RegExp("api"), (route) => route.fulfill({ status: 200, '
            'body: "[]", contentType: "application/json", '
            'headers: {"Access-Control-Allow-Origin": "*"} }));'
        ]

    def test_check_true(self) -> None:
        action = {"action": "check", "target": LABEL, "checked": True}
        assert rendered(action) == ['page.get_by_label("Country", exact=True).set_checked(True)']
        assert rendered(action, "typescript") == [
            'await page.getByLabel("Country", { exact: true }).setChecked(true);'
        ]

    def test_drag_without_a_described_drop_target(self) -> None:
        action = {"action": "drag", "target": ROLE, "dest": None}
        assert rendered(action) == ["# drag: drop target could not be described"]
        assert rendered(action, "typescript") == ["// drag: drop target could not be described"]

    @pytest.mark.parametrize("kind", ["click", "fill", "hover", "select", "check", "upload"])
    def test_element_action_without_a_target_is_a_comment(self, kind: str) -> None:
        action = {"action": kind, "target": None}
        assert rendered(action) == [f"# {kind}: not replayable (element could not be described)"]
        assert rendered(action, "typescript") == [
            f"// {kind}: not replayable (element could not be described)"
        ]

    @pytest.mark.parametrize("kind", ["teleport", "emulate_gravity"])
    def test_unknown_kind_is_a_comment(self, kind: str) -> None:
        action = {"action": kind, "target": ROLE}
        assert rendered(action) == [f"# {kind}: not supported by the generator"]
        assert rendered(action, "typescript") == [f"// {kind}: not supported by the generator"]

    def test_typescript_names_the_password_variables(self) -> None:
        pw = {"kind": "css", "value": "#pw", "frames": [], "password": True}
        code = render_test(
            [{"action": "fill", "target": pw}, {"action": "fill", "target": pw}], "t", "typescript"
        )
        assert "// Set these environment variables first: BC_SECRET_1, BC_SECRET_2\n" in code
        assert 'await page.locator("#pw").fill(process.env.BC_SECRET_2!);' in code

    def test_python_imports_only_what_the_body_uses(self) -> None:
        code = render_test([{"action": "navigate", "url": "https://x.com"}], "t")
        assert "import os" not in code and "import re" not in code
        pw = {"kind": "css", "value": "#pw", "frames": [], "password": True}
        code = render_test([{"action": "fill", "target": pw}], "t")
        assert "\nimport os\n\nfrom playwright" in code
        assert "# Set these environment variables first: BC_SECRET_1\ndef test_t" in code


class TestPageSteps:
    """Steps that act on the page or the browser context rather than on an element."""

    def test_click_at_keeps_button_and_count(self) -> None:
        action = {"action": "click_at", "x": 10, "y": 20, "button": "right", "click_count": 2}
        assert rendered(action) == ['page.mouse.click(10, 20, button="right", click_count=2)']
        assert rendered(action, "typescript") == [
            'await page.mouse.click(10, 20, { button: "right", clickCount: 2 });'
        ]

    def test_unmock_everything(self) -> None:
        action = {"action": "unmock", "pattern": None}
        assert rendered(action) == ["page.context.unroute_all()"]
        assert rendered(action, "typescript") == ["await page.context().unrouteAll();"]

    @pytest.mark.parametrize("pattern", ["*/api/data", "/api/", "re:users/\\d+"])
    @pytest.mark.parametrize("language", ["python", "typescript"])
    def test_unmock_names_the_mocks_matcher(self, pattern: str, language: str) -> None:
        # unroute() removes only routes whose matcher is equal, so it must be the same one.
        (route,) = rendered({"action": "mock", "pattern": pattern, "abort": True}, language)
        (unroute,) = rendered({"action": "unmock", "pattern": pattern}, language)
        matcher = route[route.index("route(") + len("route(") : route.index(", ")]
        assert unroute.endswith(f"unroute({matcher}){'' if language == 'python' else ';'}")

    def test_new_tab_without_a_url(self) -> None:
        action = {"action": "tab_new", "url": None}
        assert rendered(action) == ["page = page.context.new_page()"]
        assert rendered(action, "typescript") == ["page = await page.context().newPage();"]

    def test_closing_the_active_tab_moves_to_the_last_one(self) -> None:
        action = {"action": "tab_close", "index": 0, "active": True}
        assert rendered(action) == [
            "page.close()",
            "page = page.context.pages[-1] if page.context.pages else page.context.new_page()",
        ]
        assert rendered(action, "typescript") == [
            "await page.close();",
            "page = page.context().pages().at(-1) ?? (await page.context().newPage());",
        ]

    def test_new_tabs_get_the_screen_size_and_color_scheme(self) -> None:
        size = {"width": 390, "height": 664}
        actions = [
            {"action": "emulate_device", "device": "iPhone 13", "viewport": size},
            {"action": "emulate_viewport", "width": 500, "height": 600},
            {"action": "emulate_color_scheme", "scheme": "dark"},
            {"action": "emulate_geolocation", "latitude": 1, "longitude": 2, "accuracy": 3},
            {"action": "tab_new", "url": "https://x.com"},
        ]
        tail = render_test(actions, "t").splitlines()[-4:]
        assert tail == [
            "    page = page.context.new_page()",
            '    page.set_viewport_size({"width": 500, "height": 600})',
            '    page.emulate_media(color_scheme="dark")',
            '    page.goto("https://x.com")',
        ]

    def test_closing_the_active_tab_applies_setup_only_to_a_replacement(self) -> None:
        actions = [
            {"action": "emulate_viewport", "width": 500, "height": 600},
            {"action": "emulate_color_scheme", "scheme": "dark"},
            {"action": "tab_close", "index": 0, "active": True},
        ]
        assert render_test(actions, "t").splitlines()[-7:] == [
            "    page.close()",
            "    if page.context.pages:",
            "        page = page.context.pages[-1]",
            "    else:",
            "        page = page.context.new_page()",
            '        page.set_viewport_size({"width": 500, "height": 600})',
            '        page.emulate_media(color_scheme="dark")',
        ]
        assert render_test(actions, "t", "typescript").splitlines()[-9:] == [
            "  await page.close();",
            "  if (page.context().pages().length) {",
            "    page = page.context().pages()[page.context().pages().length - 1];",
            "  } else {",
            "    page = await page.context().newPage();",
            "    await page.setViewportSize({ width: 500, height: 600 });",
            '    await page.emulateMedia({ colorScheme: "dark" });',
            "  }",
            "});",
        ]

    def test_new_tabs_after_a_reset_get_nothing(self) -> None:
        actions = [
            {"action": "emulate_color_scheme", "scheme": "dark"},
            {"action": "emulate_reset", "viewport": {"width": 1280, "height": 720}},
            {"action": "tab_new", "url": None},
        ]
        assert render_test(actions, "t", "typescript").splitlines()[-2:] == [
            "  page = await page.context().newPage();",
            "});",
        ]

    @pytest.mark.parametrize(
        ("profile", "python", "typescript"),
        [
            (
                "none",
                ["page.context.set_offline(False)"],
                ["await page.context().setOffline(false);"],
            ),
            (
                "slow-3g",
                [
                    "page.context.set_offline(False)",
                    '# emulate(network="slow-3g") is not replayed: throttling needs a Chromium CDP '
                    "session",
                ],
                [
                    "await page.context().setOffline(false);",
                    '// emulate(network="slow-3g") is not replayed: throttling needs a Chromium CDP '
                    "session",
                ],
            ),
        ],
    )
    def test_network(self, profile: str, python: list[str], typescript: list[str]) -> None:
        action = {"action": "emulate_network", "profile": profile}
        assert rendered(action) == python
        assert rendered(action, "typescript") == typescript

    def test_device_cleared(self) -> None:
        size = {"width": 1280, "height": 720}
        action = {"action": "emulate_device", "device": None, "viewport": size}
        assert rendered(action) == [
            "for tab in page.context.pages:",
            '    tab.set_viewport_size({"width": 1280, "height": 720})',
            "page.reload()",
        ]


class TestLocators:
    @pytest.mark.parametrize(
        ("target", "python", "typescript"),
        [
            ({"kind": "testid", "value": "save"}, 'get_by_test_id("save")', 'getByTestId("save")'),
            (
                {"kind": "placeholder", "value": "Area code"},
                'get_by_placeholder("Area code", exact=True)',
                'getByPlaceholder("Area code", { exact: true })',
            ),
            (
                {"kind": "text", "value": "Sign in"},
                'get_by_text("Sign in", exact=True)',
                'getByText("Sign in", { exact: true })',
            ),
            (
                {"kind": "label", "value": "Email"},
                'get_by_label("Email", exact=True)',
                'getByLabel("Email", { exact: true })',
            ),
            ({"kind": "css", "value": "#q"}, 'locator("#q")', 'locator("#q")'),
            (
                {"kind": "css", "value": "body > div:nth-of-type(2)", "first": True},
                'locator("body > div:nth-of-type(2)").first',
                'locator("body > div:nth-of-type(2)").first()',
            ),
        ],
    )
    def test_candidate_kinds(self, target: dict[str, Any], python: str, typescript: str) -> None:
        action = {"action": "click", "target": target}
        assert rendered(action) == [f"page.{python}.click()"]
        assert rendered(action, "typescript") == [f"await page.{typescript}.click();"]

    @pytest.mark.parametrize(
        ("frame", "selector"),
        [
            ({"kind": "css", "value": "#pay"}, '"#pay"'),
            ({"kind": "testid", "value": "checkout"}, '"[data-testid=\\"checkout\\"]"'),
            (
                {"kind": "role", "role": "region", "name": "Pay"},
                '"internal:role=region[name=\\"Pay\\"s]"',
            ),
            ({"kind": "text", "value": "Pay"}, '"iframe"'),
            # Quotes in a value must not end the attribute selector early.
            ({"kind": "testid", "value": 'a"b'}, '"[data-testid=\\"a\\\\\\"b\\"]"'),
            (
                {"kind": "role", "role": "region", "name": 'say "pay"'},
                '"internal:role=region[name=\\"say \\\\\\"pay\\\\\\"\\"s]"',
            ),
            # Non-ASCII stays as it is inside the selector: CSS has no \\u escape.
            ({"kind": "testid", "value": "café"}, '"[data-testid=\\"caf\\u00e9\\"]"'),
        ],
    )
    def test_frame_selectors(self, frame: dict[str, Any], selector: str) -> None:
        target = {"kind": "css", "value": "#go", "frames": [frame]}
        action = {"action": "click", "target": target}
        assert rendered(action) == [f'page.frame_locator({selector}).locator("#go").click()']
        assert rendered(action, "typescript") == [
            f'await page.frameLocator({selector}).locator("#go").click();'
        ]

    def test_nested_frames_outermost_first(self) -> None:
        frames = [{"kind": "css", "value": "#outer"}, {"kind": "css", "value": "#inner"}]
        action = {"action": "hover", "target": {**ROLE, "frames": frames}}
        assert rendered(action) == [
            'page.frame_locator("#outer").frame_locator("#inner")'
            '.get_by_role("button", name="Go", exact=True).hover()'
        ]


class FakeLocator:
    """Stands in for a Playwright locator built from one candidate."""

    def __init__(self, matches: list[object]) -> None:
        self.matches = matches

    async def count(self) -> int:
        return len(self.matches)

    async def evaluate(self, _script: str, handle: object) -> bool:
        return self.matches[0] is handle


class TestPick:
    TARGET = object()
    OTHER = object()
    CANDIDATES: ClassVar[list[dict[str, Any]]] = [
        {"kind": "testid", "value": "save"},
        {"kind": "role", "role": "textbox", "name": "Phone"},
        {"kind": "label", "value": "Phone"},
        {"kind": "placeholder", "value": "Area code"},
        {"kind": "text", "value": "Save"},
        {"kind": "css", "value": "#area"},
    ]

    def _frame(self, **found: Any) -> MagicMock:
        """A frame whose get_by_* builders return what ``found`` says, or raise."""
        frame = MagicMock()
        for method in (
            "get_by_test_id",
            "get_by_role",
            "get_by_label",
            "get_by_placeholder",
            "get_by_text",
            "locator",
        ):
            result = found.get(method, [])
            if isinstance(result, Exception):
                getattr(frame, method).side_effect = result
            else:
                getattr(frame, method).return_value = FakeLocator(result)
        return frame

    async def test_skips_broken_ambiguous_and_wrong_candidates(self) -> None:
        frame = self._frame(
            get_by_test_id=ValueError("bad selector"),
            get_by_role=[self.TARGET, self.OTHER],
            get_by_label=[self.OTHER],
            get_by_placeholder=[self.TARGET],
        )
        info = {"candidates": self.CANDIDATES}
        assert await _pick(frame, self.TARGET, info) == self.CANDIDATES[3]
        frame.get_by_placeholder.assert_called_once_with("Area code", exact=True)

    async def test_falls_back_to_the_last_candidate_with_first(self) -> None:
        frame = self._frame(locator=[self.OTHER, self.TARGET])
        info = {"candidates": self.CANDIDATES}
        picked = await _pick(frame, self.TARGET, info)
        assert picked == {"kind": "css", "value": "#area", "first": True}
        assert "first" not in self.CANDIDATES[-1]

    async def test_builds_each_kind_with_exact_matching(self) -> None:
        frame = self._frame(get_by_text=[self.TARGET])
        info = {"candidates": self.CANDIDATES}
        assert await _pick(frame, self.TARGET, info) == self.CANDIDATES[4]
        frame.get_by_test_id.assert_called_once_with("save")
        frame.get_by_role.assert_called_once_with("textbox", name="Phone", exact=True)
        frame.get_by_label.assert_called_once_with("Phone", exact=True)
        frame.get_by_text.assert_called_once_with("Save", exact=True)


class TestDescribeTarget:
    async def test_element_gone(self) -> None:
        locator = MagicMock()
        locator.element_handle = AsyncMock(return_value=None)
        with pytest.raises(ValueError, match="element is gone"):
            await describe_target(locator)

    async def test_element_without_a_frame(self) -> None:
        handle = MagicMock()
        handle.owner_frame = AsyncMock(return_value=None)
        locator = MagicMock()
        locator.element_handle = AsyncMock(return_value=handle)
        with pytest.raises(ValueError, match="element has no frame"):
            await describe_target(locator)

    async def test_manager_logs_an_undescribable_element_as_none(self) -> None:
        locator = MagicMock()
        locator.element_handle = AsyncMock(side_effect=TimeoutError("detached"))
        assert await BrowserManager().codegen_target(locator) is None
