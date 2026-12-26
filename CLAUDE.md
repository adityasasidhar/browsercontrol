# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

BrowserControl is an MCP (Model Context Protocol) server that gives AI agents
vision-first browser automation via Playwright. Its defining idea is **Set of
Marks (SoM)**: every action returns an annotated screenshot where interactive
elements are overlaid with numbered red boxes, so the agent acts by referring to
an element's number (`click(7)`) instead of CSS selectors or XPath.

## Commands

This project uses `uv` for all dependency and task management. `make help` lists shortcuts
(`make check` = lint + mypy + pytest).

```bash
uv sync                                    # Install runtime + dev deps
uv run playwright install chromium         # One-time: install the default browser engine
uv run playwright install firefox          # Install Firefox for BROWSER_ENGINE=firefox

uv run pytest                              # Run all tests
uv run pytest tests/test_navigation.py     # Run a single test file
uv run pytest tests/test_navigation.py::TestScroll::test_scroll_down_medium   # Single test
uv run pytest --cov=browsercontrol         # With coverage
BROWSER_ENGINE=firefox uv run pytest -m browser   # Run the integration suite on Firefox

uv run ruff check .                        # Lint
uv run ruff check . --fix                  # Lint + autofix
uv run ruff format .                       # Format (line length 100, double quotes)
uv run mypy browsercontrol/                # Type-check (strict mode)
uv run bandit -c pyproject.toml -r . --exclude ./tests,./.venv   # Security scan
uv run pre-commit run --all-files          # Run every hook (mirrors the CI lint job)
uv run python scripts/gen_tools_json.py    # Regenerate docs/public/tools.json after changing a tool
(cd docs && npm ci && npm run build)       # Build the VitePress docs site (gated in docs.yml)

uv run fastmcp dev inspector browsercontrol/server.py   # Run the server with the MCP Inspector
browsercontrol                                # Run the installed server (also: python -m browsercontrol)
browsercontrol --transport http --port 8000   # Streamable HTTP at /mcp (add --isolate-clients)
```

CI (`.github/workflows/ci.yml`) gates on the lint job first, then runs tests
(Python 3.11 and 3.14 on Linux/Windows/macOS, 3.12 and 3.13 on Linux) plus
bandit and mypy. Keep that matrix in step with `requires-python`. Run `ruff check`, `ruff format`, and
`pytest` locally before pushing.

## Architecture

The flow is: agent calls an MCP tool → tool drives the Playwright page → a fresh
annotated screenshot + element map is captured → both are returned to the agent.

**`browser.py` — the heart of the system.** Exposes a single module-global
`browser = BrowserManager()` instance. Key behaviors to understand before
touching anything:

- **Everything page-related goes through the current session.** The manager
  holds `Session` objects (`session.py`): `"default"` (the persistent profile, or
  the Chrome attached over CDP) plus isolated contexts from `session(action="create")`.
  `browser.session` resolves the session the calling MCP client is bound to via
  the `current_client` contextvar, which `SessionBindingMiddleware`
  (`resources.py`) sets per tool call. The key comes from `_client_key`, never
  plain `ctx.session_id`: on the session-less MCP 2026-07-28 protocol (fastmcp
  4's default) `session_id` is new on every request. The key is the named
  `BROWSER_AUTH_TOKENS` token, else the legacy session id, else `"process"` on
  stdio/in-memory; session-less HTTP clients with no named token share `""`.
  `_context`, `_page`, `_console_logs`,
  `_network_requests`, `_page_errors`, and `_request_map` are properties onto
  that session (tests assign them directly). Code that runs outside a tool call
  (event listeners) must capture its `Session` explicitly, never read
  `browser.session`.
- Launch vs attach: `start()` launches a persistent context with the selected
  `BROWSER_ENGINE`. A CDP URL set through `BROWSER_CDP_URL` or
  `connect_over_cdp()` selects CDP mode and requires Chromium. In CDP mode
  the default context is the user's own browser: `stop()` only disconnects, and
  the agent gets a new tab instead of taking over an existing one.
- **Tools call `await browser.settle()` after acting**, not
  `wait_for_load_state`. It waits for DOMContentLoaded, then in-flight requests
  (`network_quiet` over the session's `request_map`), then DOM mutations, all
  bounded by `BROWSER_SETTLE_TIMEOUT`.

- `screenshot_with_som()` is called at the end of nearly every tool. It runs
  `get_interactive_elements()`, **replaces the active tab's element map** with
  1-indexed IDs in reading order, and, if the response mode wants an image, takes
  the screenshot and draws the numbered boxes (`output.render`, which calls `marks.draw_marks` for the drawing). Maps are kept per
  tab (`_element_maps`), so IDs never resolve against another tab.
- **Response modes** (`output.py`): `image`/`text`/`diff`/`none`, from
  `session.response_mode` (set by `set_response_mode`) else `BROWSER_RESPONSE_MODE`.
  When no image is due, `screenshot_with_som` returns `b""`, `get_screenshot_with_summary`
  writes a text summary instead and flags the call, and `ImageOmissionMiddleware`
  (`tools/_summary.py`) drops the empty image from the result. Tools keep returning
  `tuple[str, Image]` either way. `screenshot()` passes `force_image=True`. Images are
  encoded per `BROWSER_IMAGE_FORMAT`/`_QUALITY`/`_MAX_WIDTH`; `session.image_scale`
  records the downscale so `click(x=, y=)` maps image pixels back to the page.
- **Element IDs are stable** (`stable_ids.py`, one `IdRegistry` per tab in
  `_id_registries`). Every collection rebuilds the map, but an element keeps its
  number while its node (persistent `data-bc-key` tag, same fingerprint) or an
  identical re-render (same frame, fingerprint and DOM path) is on the page.
  Numbering restarts only on a new document (per-frame doc token) or a route
  change where nothing matched, never on a scroll. `resolve_element` re-collects
  once (`refresh_element_map`) when `locate` fails, so a moved or re-rendered
  element is still acted on; an ID the tab issued before that is now gone raises
  `StaleElementError`. `shown_element_map()` is the map last shown to the agent
  (the diff response mode compares against it, not the refreshed one).
- **Tools act through `await browser.resolve_element(id)`**, which returns a
  Playwright `Locator` and raises `ElementNotFoundError` / `StaleElementError`
  (both `ElementError`). Tools catch `ElementError` and return
  `element_error_result(browser, e)` from `tools/_summary.py`. Never act at an
  element's stored coordinates (`elementFromPoint`, `mouse.click`): that hits
  shadow hosts, `<iframe>` elements, and overlays instead of the target.

**`elements.py` — detection and resolution.** `collect_elements()` runs injected
JS in **every frame** (`page.frames`, so cross-origin iframes too), recursing into
open shadow roots. It keeps visible, unobscured elements (hit-tested; matched by
selector or by a non-inherited `cursor: pointer`), flags disabled ones, and tags
each with `data-bc-id`. `locate()` finds the element again by that tag through a
frame-scoped locator and refuses it as stale if it is gone or moved. The moved
check compares frame-local boxes on purpose: Playwright's `bounding_box()` is off
by the iframe border for elements inside cross-origin frames.

- The browser uses `launch_persistent_context` against a profile directory
  (`~/.browsercontrol/user_data` for Chromium or `~/.browsercontrol/user_data-firefox`
  for Firefox by default), so cookies, localStorage, and login state persist across
  server restarts. Both engines use the system proxy but reach loopback directly
  (`tests/test_launch_real_browser.py`).
- Captured data lives on the `Session`, filled by `attach_page_listeners` in
  `session.py` (auto-wired to every new page/popup of that session's context):
  console, page errors, network (with headers, POST data, and the live
  `Response` kept under `_response` so bodies are read on demand), JS dialogs
  (answered per `session.dialog_policy`), and downloads (saved to
  `BROWSER_DOWNLOADS_DIR`). Dialogs and downloads push `session.notices`, which
  `get_screenshot_with_summary` drains into `Notice:` lines at the top of the
  next tool result. Keys starting with `_` are internal and stripped before
  serializing (resources, HAR).
- **Codegen action log.** `export_test` (`codegen.py`) renders
  `session.actions`. Element tools call `target = await
  browser.codegen_target(locator)` *before* acting (it verifies role/label/text/
  CSS candidates against the live page, which may navigate away afterwards) and
  `browser.log_action(kind, target, ...)` *after* success. `log_action` drops
  the text of password fields. New element actions should do the same, and
  `codegen._step` needs a renderer for any new action kind.
- Page scrolling goes through `scroll_page` (`scrolling.py`), never `window.scrollBy`: many apps
  scroll an inner box while the page itself can't move.
- Emulation (`emulation.py`) uses a per-page CDP session for user agent, touch,
  timezone, and throttling, but screen size must go through
  `page.set_viewport_size`: Playwright re-applies its own viewport on every
  screenshot, wiping a CDP device-metrics override. Settings are stored in
  `session.emulation` and re-applied to new tabs.

**`server.py` — composition root.** Creates the `FastMCP` instance, attaches a
`lifespan` context manager that only stops the browser (it starts on the first
tool call, so the MCP handshake never waits on a launch or download), adds
`SessionBindingMiddleware`, calls each `register_*_tools(mcp)`, and registers the
`browser://` resources (`resources.py`; they read the caller's session and never
start the browser). `__main__.py` picks the transport (`--transport`/
`BROWSER_TRANSPORT`), wraps the HTTP/SSE app in bearer-token auth when
`BROWSER_AUTH_TOKEN` is set (`auth.py`), and warns when HTTP binds a non-loopback
host, saying whether the token is set. The server-level `instructions` string is the prompt the
agent sees describing available tools. It is hand-maintained; update it whenever
you add, rename, or remove a tool or change its parameters.
`tests/test_server.py` fails if the `- name(params)` lines drift from the
registered tools. Tools register by toolset (`TOOLSET_REGISTRARS`, chosen with
`BROWSER_TOOLSETS`), and each instructions section belongs to one toolset
(`SECTION_TOOLSETS`): list a new tool in the section of the toolset whose module
registers it, or the per-toolset test fails.

**`tools/` — one module per category** (navigation, search, interaction, batch,
waiting, forms, content, extract, devtools, network, emulate, recording, tabs,
sessions). Each exports a single `register_<category>_tools(mcp)`
function that defines inner `async` functions decorated with `@mcp.tool()`.
Conventions every tool follows:

- Signature returns `tuple[str, Image]`: a human-readable status string plus the
  annotated screenshot.
- Starts with `await browser.ensure_started()`, which boots the browser on first
  use (one launch at a time, under `_start_lock`).
- Data-only tools (extraction, network details, listings) return `str` with no
  screenshot.
- **One tool per family, chosen by arguments.** Related operations share one tool
  (`tabs(action=...)`, `cookies(action=...)`, `emulate(...)`, `click(button, count)`)
  rather than one tool each; keep the tool count low and add a new operation as an
  `action` or option of the existing tool. Selector parameters are `Literal[...]`
  (they become JSON-schema enums). The operations are private inner `_helpers`, and
  the `@mcp.tool()` dispatcher validates argument combinations and calls them.
  A dispatcher whose actions mix data and screenshots returns `str | tuple[str, Image]`.
- `act` (`tools/batch.py`) has its own per-step executor rather than
  calling other tools; a new element action usually needs a step there too.
- Ends by building the result via `get_screenshot_with_summary(browser)` from
  `tools/_summary.py`. It takes the manager as an argument on purpose: passing
  the module's own `browser` keeps the per-module test patching working.

**`navigation_policy.py`** — the one place that decides whether a caller-supplied URL may be
opened (`BROWSER_ALLOWED_DOMAINS`, `BROWSER_ALLOW_UNSAFE_SCHEMES`). Every tool that navigates to a
caller-supplied URL (`navigate`, `act`'s navigate step, `tabs(action="new")`, `session(action="create")`) calls
`check_navigation_allowed(url)` before touching the browser; a new such tool must too.

**`config.py`** — a `Config` dataclass loaded once at import via
`Config.from_env()` into a global `config`. All settings come from `BROWSER_*`
and `LOG_LEVEL` env vars (see README for the full table). Because it is read at
import time, env changes require a server restart.

## Testing conventions

Almost all tests **do not launch a real browser** — everything is mocked. The
exceptions (marker `browser`, skipped when the selected browser is unavailable)
drive a real headless Chromium, installed Chrome, or Playwright Firefox against
local fixture pages (besides the three described below, `test_scroll_real_browser.py`,
`test_typing_real_browser.py`, and `test_launch_real_browser.py`; run the matching one after
touching `scrolling.py`, text entry in `interaction.py`, or the launch flags):
`tests/test_som_real_browser.py` (Set of Marks and stable IDs; run it after any change
to `elements.py` or `stable_ids.py`: mocks cannot tell whether an ID reaches the right
element),
`tests/test_features_real_browser.py` (find, act, dialogs, downloads, settling,
network, extraction, emulation, sessions, CDP attach, HTTP transport), and
`tests/test_codegen_real_browser.py` (exports the session and replays the
generated test in a separate Playwright process, which must reproduce the page's
event log). Run the second after touching `session.py`, `emulation.py`, or the
tools that use them: two of its bugs (viewport reset on screenshot, throttling
undoing offline) were invisible to mocks. Run the third after touching
`codegen.py` or anything that calls `log_action`; `tests/test_codegen.py` checks
the rendered line of every logged action kind without a browser. The mocked
pattern:

- `tests/conftest.py` provides `mock_browser_manager` (a fully stubbed
  `BrowserManager`), `mock_page`, `mock_context`, and `sample_element_map`. The
  stub is a `MagicMock`, so any new **async** manager method a tool awaits (like
  `settle`, `codegen_target`) must be added there as an `AsyncMock`, or every
  tool test using it fails with "can't be used in 'await' expression".
- A test registers the tools onto a throwaway `FastMCP("test")`, then patches the
  module-level `browser` symbol **in that specific tool module** (e.g.
  `patch("browsercontrol.tools.navigation.browser", mock_browser_manager)`) —
  because each tool module does `from browsercontrol.browser import browser`, it
  holds its own reference that must be patched independently.
- The tool callable is reached by name and then called directly:
  `tool = await mcp_server.get_tool("navigate")` then `await tool.fn(...)`.
- `asyncio_mode = "auto"` is set, so `async def test_*` runs without an explicit
  marker (though existing tests also add `@pytest.mark.asyncio`).

When adding a tool, add a test covering both the happy path and graceful error
handling, following the existing per-module test files.

## Conventions

- Python 3.11.5+. Type hints are required and checked by mypy in **strict** mode
  (`disallow_untyped_defs`, etc.) — annotate fully.
- Commits follow Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`) and are signed off
  (`git commit -s`, DCO enforced in CI; PR titles are checked too). PRs explain the
  user-visible change, link related issues, include tests and docs when interfaces change, and
  attach screenshots for visual or docs-site changes.
- Do not commit credentials; use the documented `BROWSER_*` environment variables for local
  configuration.
- The docs site is VitePress (`docs/`, theme in `docs/.vitepress/`). Adding or changing a
  tool means updating `docs/reference/<category>.md` (heading `` ## `name` {#name} `` plus every
  parameter) and running `scripts/gen_tools_json.py`; `tests/test_docs.py` fails otherwise.
- Tools must build results via the shared `get_screenshot_with_summary` helper;
  `tests/test_element_summary.py` fails if a tool module defines its own copy.
- Keep tool docstrings actionable: FastMCP exposes them to clients.
- Every file is capped at 800 lines (pre-commit `max-lines`). `browser.py` is the largest
  (about 670 lines), so put new manager-adjacent logic in its own module (as `session.py`,
  `emulation.py`, `codegen.py`, and `marks.py` do) rather than growing the manager.
- Pre-commit hooks run on commit: ruff lint + format, bandit, actionlint on the
  workflows, `uv-lock`, `max-lines`, the standard whitespace/YAML/TOML/JSON file
  checks, and **Tach** import boundaries (`tach.toml`): the core modules
  (`browser`, `codegen`, `config`, `elements`, `emulation`, `marks`, `scrolling`, `session`) must not
  import `tools` or `server`, and `tools` must not import `server`.
  `git commit --no-verify` bypasses them but CI will still enforce them.
- The version is set in `pyproject.toml`; `__version__` and the HAR creator read
  it from package metadata. A release must also bump `plugin.json`,
  `package.json`, and both files in `.claude-plugin/` (`tests/test_version.py`
  checks). The steps are in `docs/project/contributing.md#release`.
