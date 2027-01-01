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
browsercontrol --install-browser [--with-deps]   # Same, through installer.py (follows --browser)

uv run pytest                              # Run all tests
uv run pytest tests/test_navigation.py     # Run a single test file
uv run pytest tests/test_navigation.py::TestScroll::test_scroll_down_medium   # Single test
uv run pytest --cov=browsercontrol         # With coverage
BROWSER_ENGINE=firefox uv run pytest -m browser   # Run the integration suite on Firefox
uv run pytest -m firefox_extension         # Stock Firefox + the extension (needs firefox, geckodriver)
(cd extension/firefox && npm ci && npm test && npm run lint)   # The extension's own JS tests

uv run ruff check .                        # Lint
uv run ruff check . --fix                  # Lint + autofix
uv run ruff format .                       # Format (line length 100, double quotes)
uv run mypy browsercontrol/                # Type-check (strict mode)
uv run bandit -c pyproject.toml -r . --exclude ./tests,./.venv   # Security scan
uv run pre-commit run --all-files          # Run every hook (mirrors the CI lint job)
uv run python scripts/gen_tools_json.py    # Regenerate docs/public/tools.json after changing a tool
uv run python scripts/gen_extension_scripts.py   # Regenerate the extension's page scripts after changing shared JS
(cd docs && npm ci && npm run build)       # Build the VitePress docs site (gated in docs.yml)

uv run fastmcp dev inspector browsercontrol/server.py   # Run the server with the MCP Inspector
browsercontrol                                # Run the installed server (also: python -m browsercontrol)
browsercontrol --transport http --port 8000   # Streamable HTTP at /mcp (add --isolate-clients)

uv run evals/run.py --selfcheck            # Benchmark harness check with a scripted model (free)
uv run python assets/benchmark/render.py   # Redraw the README charts from docs/.vitepress/theme/benchmarks.json
```

`evals/` compares BrowserControl with Playwright MCP and Chrome DevTools MCP (see `evals/README.md`).
Any run without `--selfcheck` spends model-provider credit, so ask first. Don't tune the server on
its `heldout` suite.

CI (`.github/workflows/ci.yml`) gates on the lint job first, then runs tests
(Python 3.11 and 3.14 on Linux/Windows/macOS, 3.12 and 3.13 on Linux; these skip
`-m firefox_extension`) plus bandit and mypy. A separate `firefox-extension` job runs
the extension's npm tests and lint, then the `firefox_extension` pytest suite. Keep the
matrix in step with `requires-python`. Run `ruff check`, `ruff format`, and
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
  `BROWSER_ENGINE`. If Playwright's build is missing, Chromium first tries the
  installed Google Chrome (own profile, `<user_data>-chrome`), then `installer.py`
  downloads the engine (`install_browser`; `--install-browser` does it ahead of time).
  A CDP URL set through `BROWSER_CDP_URL` or
  `connect_over_cdp()` selects CDP mode and requires Chromium. In CDP mode
  the default context is the user's own browser: `stop()` only disconnects, and
  the agent gets a new tab instead of taking over an existing one. The third way in
  is the user's Firefox through the extension (`firefox/`, below).
- **Tools call `await browser.settle()` after acting**, not
  `wait_for_load_state`. It waits for DOMContentLoaded, then in-flight requests
  (`network_quiet` over the session's `request_map`), then DOM mutations, all
  bounded by `BROWSER_SETTLE_TIMEOUT`.

- `screenshot_with_som()` is called at the end of nearly every tool. It runs
  `get_interactive_elements()`, **replaces the active tab's element map** with
  1-indexed IDs in reading order, and, if the response mode wants an image, takes
  the screenshot and draws the numbered boxes (`output.render`, which calls `marks.draw_marks` for the drawing). Maps are kept per
  tab (`_element_maps`), so IDs never resolve against another tab. That state lives
  in an engine-neutral `SetOfMarks` (`som.py`, `browser._som`): collecting, the
  screenshot, and re-finding an element come from a `TabHandle`, which is either a
  Playwright page or a shared Firefox tab (`firefox/tab.py`).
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

- Elements clickable only through JavaScript are found because `WATCH_CLICKS_JS`, an init
  script, records which ones get click listeners. It must be installed before the page loads
  (`add_init_script`), and it does not run in the Firefox extension.
- SVG elements have no `innerText`; read labels through `visibleText(el)` in `ELEMENT_LABEL_JS`.
- `page_text.py` adds the visible text that the element list leaves out, only lines new since
  the last result. It reads the main frame only and does not run in the Firefox extension.
- The Firefox extension ships generated copies of these scripts and of others in `tools/`
  (listed in `scripts/gen_extension_scripts.py`); `tests/test_extension_scripts.py` fails when
  they are stale.

- The browser uses `launch_persistent_context` against a profile directory
  (`~/.browsercontrol/user_data` for Chromium or `~/.browsercontrol/user_data-firefox`
  for Firefox by default), so cookies, localStorage, and login state persist across
  server restarts. Chromium launch args include localhost proxy bypass.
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
- Emulation (`emulation.py`) uses a per-page CDP session for user agent, touch,
  timezone, and throttling, but screen size must go through
  `page.set_viewport_size`: Playwright re-applies its own viewport on every
  screenshot, wiping a CDP device-metrics override. Settings are stored in
  `session.emulation` and re-applied to new tabs.

**`firefox/` — the user's own Firefox, through the extension** (`extension/firefox/`
holds the WebExtension itself). `connect(browser="firefox")` stops the managed
Playwright browser and sets `browser.firefox` to a `FirefoxAttachment`; `FirefoxMode`
(`firefox/mode.py`) is mixed into `BrowserManager` to keep `browser.py` under its cap.

- The extension connects out to `bridge.py`, a WebSocket server on 127.0.0.1
  (`BROWSER_FIREFOX_PORT`, default 9233) that accepts only `moz-extension://` origins.
  `pairing.py` pairs once with a code shown in `connect`'s result, then both sides prove
  they hold the stored secret (`firefox-pairing.json`) by HMAC without sending it. The
  messages are in `protocol.py`; every user-facing string is in `messages.py`.
- `attachment.py` sends one protocol operation per call and maps extension errors onto
  the exceptions tools already handle. The agent sees only tabs the user shared.
- Only the tools in `FIREFOX_TOOLS` (`tools/_firefox_mode.py`) work there;
  `FirefoxModeMiddleware` refuses the rest with one message. A Firefox-capable tool
  branches on `if (firefox := browser.firefox) is not None:` into an `_ff_*` helper and
  runs it through `firefox_call(browser, ...)`, which syncs tab events first and turns
  `FIREFOX_NOTICES` (no shared tab, a page Firefox keeps out) into the result. Making
  another tool work in Firefox means a protocol operation, an extension handler, an
  `_ff_*` path, and an entry in `FIREFOX_TOOLS`.

**`turns.py` — one call at a time per session.** Models send several calls at once, and each
result renumbers the page, so `SessionBindingMiddleware` runs a session's calls in arrival order
(other sessions run in parallel). A tool that waits for another call to do something, like
`wait_for_response`, must wait inside `async with let_others_run():`.

**`server.py` — composition root.** Creates the `FastMCP` instance, attaches a
`lifespan` context manager that only stops the browser (it starts on the first
tool call, so the MCP handshake never waits on a launch or download), adds
`FirefoxModeMiddleware`, `SessionBindingMiddleware`, and `ImageOmissionMiddleware`,
calls each `register_*_tools(mcp)`, and registers the
`browser://` resources (`resources.py`; they read the caller's session and never
start the browser). `__main__.py` picks the transport (`--transport`/
`BROWSER_TRANSPORT`), wraps the HTTP/SSE app in bearer-token auth when
`BROWSER_AUTH_TOKEN` is set (`auth.py`), and warns when HTTP binds a non-loopback
host, saying whether the token is set. The server-level `instructions` string is the prompt the
agent sees: a few usage notes and the tool names by group. Clients send it and every tool
definition with each model step, so keep both short (`tests/test_server.py` has a budget)
and don't repeat parameters there. It is hand-maintained; update it whenever you add,
rename, or remove a tool, or `tests/test_server.py` fails. Tools register by toolset (`TOOLSET_REGISTRARS`, chosen with
`BROWSER_TOOLSETS`), and each line of the overview belongs to one toolset
(`SECTION_TOOLSETS`): list a new tool on the line of the toolset whose module
registers it, or the per-toolset test fails. The `CompactSchemas` transform
(`tools/_compact_schema.py`) trims the listed schemas, not what the tools accept. With
`BROWSER_TOOL_LOADING=on-demand` (`tools/_on_demand.py`) only `PINNED_TOOLS` are listed, and
`call_tool` runs the others, passing through the middleware again under the tool's own name.

Startup time matters: OpenCode waits only 2 seconds for a server's tools. Import heavy
optional packages where they are used, and keep `show_banner=False` in `__main__.py` (FastMCP's
banner asks PyPI about updates first).

**`tools/` — one module per category** (navigation, search, interaction, batch,
waiting, assertions, forms, content, extract, devtools, network, emulate, recording,
tabs, sessions). Each exports a single `register_<category>_tools(mcp)`
function that defines inner `async` functions decorated with `@mcp.tool()`.
`assertions.py` holds `verify`, whose passing checks are logged so `export_test`
writes them as `expect()` lines. Modules starting with `_` are shared helpers
(`_summary.py`, `_actions.py` for clicking, typing and dragging, `_dates.py`, ...), not toolsets.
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
- Mouse actions run inside `async with track_pointer(page):` (`pointer.py`), which
  draws the agent's cursor in a headed browser (a no-op when headless). Screenshots
  hide it with `HIDE_POINTER_STYLE`, so it never shows up in the agent's image.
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
local fixture pages:
`tests/test_som_real_browser.py` (Set of Marks and stable IDs; run it after any change
to `elements.py` or `stable_ids.py`: mocks cannot tell whether an ID reaches the right
element) and
`tests/test_features_real_browser.py` (find, act, dialogs, downloads, settling,
network, extraction, emulation, sessions, CDP attach, HTTP transport, and a
generated test replayed in a separate Playwright process). Run the second after
touching `session.py`, `emulation.py`, `codegen.py`, or the tools that use them:
two of its bugs (viewport reset on screenshot, throttling undoing offline) were
invisible to mocks. `tests/test_launch_real_browser.py` checks launch settings the same
way. The Firefox extension has its own marker, `firefox_extension`
(`tests/test_firefox_extension_real.py`: stock Firefox under geckodriver with the unpacked
extension, paired and shared through its popup); the other `test_firefox_*.py` files use
the scripted bridge in `tests/firefox_fakes.py`. The mocked pattern:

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
  and close to the cap, so put new manager-adjacent logic in its own module (as
  `session.py`, `emulation.py`, `codegen.py`, `marks.py`, `som.py`, and the
  `firefox/mode.py` mixin do) rather than growing the manager.
- Pre-commit hooks run on commit: ruff lint + format, bandit, actionlint on the
  workflows, `uv-lock`, `max-lines`, the standard whitespace/YAML/TOML/JSON file
  checks, and **Tach** import boundaries (`tach.toml`): the core modules (`browser`,
  `codegen`, `config`, `elements`, `emulation`, `firefox`, `marks`, `navigation_policy`,
  `output`, `session`, `som`, `stable_ids`) must not import `tools` or `server`, and
  `tools` must not import `server`.
  `git commit --no-verify` bypasses them but CI will still enforce them.
- The version is set in `pyproject.toml`; `__version__` and the HAR creator read
  it from package metadata. A release must also bump `plugin.json`, `package.json`,
  both files in `.claude-plugin/`, `extension/firefox/addon/manifest.json`, and both
  `version` fields in `server.json` (`tests/test_version.py` checks them all). The steps,
  including submitting the extension to addons.mozilla.org by hand, are in
  `docs/project/contributing.md#release`. `scripts/weekly_release.py` does the bump. Pushing a
  `v*` tag publishes to PyPI. `weekly-release.yml` also releases `main` every Sunday if a `feat:`
  or `fix:` landed, but skips when `pyproject.toml` is ahead of the last tag, so push a version
  bump together with its tag.
