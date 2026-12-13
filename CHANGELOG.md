# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- With fastmcp 4.2.9, an `http` or `sse` server bound to a loopback host refuses requests whose
  `Host` header is not `127.0.0.1`, `localhost` or `::1` (with `421`) or whose `Origin` names
  another host (with `403`). Local clients, SSH tunnels and the Docker image (bound to
  `0.0.0.0`) are unaffected. A reverse proxy that forwards its public hostname needs it listed in
  `FASTMCP_HTTP_ALLOWED_HOSTS`, for example `'["mcp.example.com"]'`. See
  [HTTP transport](https://adityasasidhar.github.io/browsercontrol/guide/http).
- Locked Playwright 1.66 (Chromium 160, Firefox 162) and websockets 17.4. The first tool call
  after upgrading may download the new browser build.

## [0.7.0] - 2026-12-12

### Added

- A Firefox extension lets the agent work in the Firefox you already use (until it's listed on
  addons.mozilla.org, load it from the repository): `connect(browser="firefox")` shows a
  pairing code to type into the extension, then the agent works in the tabs you share with
  **Share this tab** (and tabs opened from them), and nowhere else. Navigating, scrolling, `find`, clicking, typing, keys, dropdowns,
  checkboxes, reading the page, screenshots, and tabs work there, with numbered screenshots and
  stable IDs across frames and shadow roots; other tools return an error listing these.
  Input is simulated, so some sites ignore it. `BROWSER_FIREFOX_PORT` (default 9233) sets the
  local port. See [Use your own Firefox](https://adityasasidhar.github.io/browsercontrol/recipes/your-firefox).

### Changed

- **Breaking:** `connect_to_chrome` is now `connect(browser="chrome", cdp_url, disconnect)`:
  `connect_to_chrome(cdp_url)` becomes `connect(cdp_url=…)` and
  `connect_to_chrome(disconnect=True)` becomes `connect(disconnect=True)`.

### Fixed

- The server no longer starts the browser before answering the MCP handshake, so a slow
  launch (a Chromium download after a Playwright upgrade, or a profile another server holds)
  no longer makes clients time out while connecting (Claude Code allows 30 s) and leave
  BrowserControl unavailable for the session. The browser starts on the first tool call,
  and parallel first calls share one launch.

## [0.6.0] - 2026-12-11

### Added

- Firefox as a second browser engine: set `BROWSER_ENGINE=firefox` or pass `--browser firefox`.
  Chromium stays the default. Firefox keeps its own profile in
  `~/.browsercontrol/user_data-firefox`, and `--install-browser`, `make browsers`, and the
  Dockerfile (`--build-arg BROWSER_ENGINE=firefox`) install the selected engine. Attaching over
  CDP, unpacked extensions, `save_pdf`, and changing the device, timezone, or network speed with
  `emulate` require Chromium and return an error on Firefox. Devices given to
  `session(action="create")` work there without the mobile layout viewport. `localhost` skips the
  system proxy on Firefox, as it already does on Chromium.

### Changed

- **Breaking:** the server now has 39 tools instead of 80. Each family of related operations is
  one tool, chosen by its arguments, so agents get a shorter list to read and choose from. Old name
  → new call:

  | Before | Now |
  | --- | --- |
  | `navigate_to(url)`, `go_back()`, `go_forward()`, `refresh_page()` | `navigate(url)`, with `url` = `"back"`, `"forward"`, or `"reload"` for history |
  | `double_click(id)`, `right_click(id)`, `click_at(x, y)` | `click(id, count=2)`, `click(id, button="right")`, `click(x=…, y=…)` |
  | `scroll_to_element(id)` | `scroll(element_id=id)` |
  | `wait(seconds)` | `wait_for(seconds=…)` |
  | `verify_text`, `verify_url(pattern)`, `verify_value(id, expected)` | `verify(text=…)`, `verify(url=…)`, `verify(value=…, element_id=id)` |
  | `get_text(id)`, `get_accessibility_tree(id, depth)`, `get_page_info()` | `get_page_content(format="text" \| "aria" \| "info", element_id, depth)` |
  | `extract_table(…)`, `extract_links(…)` | `extract(kind="table", …)`, `extract(kind="links", …)`; `extract(schema=…)` is unchanged |
  | `create_tab`, `switch_tab`, `close_tab`, `list_tabs` | `tabs(action="new" \| "switch" \| "close" \| "list", index, url)` |
  | `create_session`, `switch_session`, `list_sessions`, `close_session`, `save_auth_state`, `list_auth_states` | `session(action="create" \| "switch" \| "list" \| "close" \| "save_auth" \| "list_auth", …)` |
  | `disconnect_chrome()` | `connect_to_chrome(disconnect=True)` |
  | `get_page_errors()` | `get_console_logs()` (now includes uncaught errors), or `get_console_logs(errors_only=True)` |
  | `run_in_console(code)` | `run_javascript(script)`, which now returns objects as JSON and reports JavaScript errors as text |
  | `get_cookies`, `set_cookie`, `delete_cookie`, `clear_cookies` | `cookies(action="get" \| "set" \| "delete" \| "clear", …)` |
  | `get_storage`, `set_storage`, `clear_storage` | `storage(action="get" \| "set" \| "clear", …)` |
  | `clear_mocks(pattern)` | `mock_route(pattern, remove=True)` |
  | `emulate_device`, `set_color_scheme`, `set_timezone`, `set_geolocation`, `throttle_network`, `reset_emulation`, and `set_viewport` | `emulate(device, width, height, color_scheme, timezone, latitude, longitude, accuracy, network, reset)`, any combination in one call; `emulate()` reports what is active |
  | `start_recording`, `stop_recording`, `take_snapshot`, `list_recordings` | `recording(action="start" \| "stop" \| "snapshot" \| "list", name)` |

  Viewport resizing moved from the `devtools` toolset to `emulation`. The `act` step names, the
  `browser://` resources, and `export_test` output are unchanged.

- The navigation policy also blocks every `chrome-*` and `moz-*` scheme, plus Firefox's `jar:`
  (which reads files inside a local archive), `page-icon:`, and `cached-favicon:`, unless
  `BROWSER_ALLOW_UNSAFE_SCHEMES=true`.

## [0.5.1] - 2026-12-08

### Security

- CDP URLs are masked wherever they are shown: the attach log line, connection errors, and the
  `connect_to_chrome` and `list_sessions` results. Hosted CDP endpoints usually carry an API key
  in the query string or as `user:key@host`, which used to be printed as given. A key in the URL
  path is not masked.

### Added

- `browsercontrol --install-browser` downloads Chromium ahead of time and exits, so the first tool
  call no longer waits for the download. `--with-deps` also installs the system libraries on Linux.

### Changed

- When the automatic Chromium download fails, the error now carries the installer's output and the
  command to run yourself, instead of Playwright's generic "Executable doesn't exist" message.

## [0.5.0] - 2026-11-27

### Added

- Stable element IDs: an element keeps its number across clicks, typing, scrolls, and screenshots
  while it stays on the page, including when a framework re-renders it as a new node. New elements
  get the next unused number, and numbering restarts on a new page. An action whose element moved
  or was re-rendered since the screenshot now finds it again by its ID instead of failing as stale,
  and `act` steps can use IDs after earlier steps changed the page. In the `diff` response mode,
  results list only new and gone elements.

- Response modes, to spend fewer tokens on screenshots: `set_response_mode(mode)` per session, or
  `BROWSER_RESPONSE_MODE` for the server. `image` (the default) is unchanged; `text` returns the URL
  and element list without an image; `diff` sends a screenshot only when the URL changes or most
  elements changed, and otherwise marks new elements `+` and lists gone ones; `none` returns an
  element count. `screenshot()` always returns an image. The server now has 80 tools.
- Image settings: `BROWSER_IMAGE_FORMAT` (`png`, `jpeg`, `webp`), `BROWSER_IMAGE_QUALITY`, and
  `BROWSER_IMAGE_MAX_WIDTH`, which downscales screenshots and draws the labels after scaling so they
  stay legible. `click_at` maps coordinates read off a downscaled image back to the page.
- `BROWSER_TOOLSETS`: offer only some tool groups (`core`, or names like `core,devtools`), with the
  server instructions listing only the tools offered. Unset offers every tool, as before.

- `BROWSER_AUTH_TOKENS`: named per-client bearer tokens (`name:token,name:token`). The name
  identifies the client, so `--isolate-clients` can keep HTTP clients apart on the current MCP
  protocol.

### Changed

- Element IDs are assigned in reading order (top to bottom, then left to right) instead of DOM order.
- Requires fastmcp 4 (from 3). Clients that negotiate the session-less MCP 2026-07-28 protocol are
  now recognized across calls: over stdio by the process, over HTTP by their named token, and on
  the older session-based protocol by their session id as before. Previously `create_session`,
  `switch_session` and `--isolate-clients` lost track of such clients after every call.
- `--isolate-clients` on `http`/`sse` without `BROWSER_AUTH_TOKENS` now logs a warning: clients on
  the current protocol can't be told apart and share one session.
- Requires Python 3.11.5 or newer (was 3.11). Python 3.11.0 to 3.11.4 are no longer supported.
  This lets the lockfile use soupsieve 4.x for every supported Python, which fixes three open
  Dependabot advisories on soupsieve 2.10.

### Fixed

- `--isolate-clients`: two new clients whose first calls arrived at the same moment could be
  bound to the same session, sharing tabs, cookies and storage, while one browser context was
  left orphaned. Each client's session is now created one at a time.

## [0.4.0] - 2026-11-27

### Added

- `BROWSER_AUTH_TOKEN`: optional bearer-token authentication for the `http` and `sse`
  transports. Requests without `Authorization: Bearer <token>` get `401`; the token is compared
  in constant time and is read from the environment only (no flag). The warning for binding to a
  non-loopback host now says whether the token is set.
- `BROWSER_ALLOWED_DOMAINS`: comma-separated domains (subdomains included) that `navigate_to`,
  `act`'s `navigate` step, `create_tab`, and `create_session` may open. Empty means no
  restriction. Blocked URLs return an error naming the URL and the setting.
- Isolated sessions can save and reuse logins: `save_auth_state(name)`, `list_auth_states()`, and an
  `auth_state` parameter on `create_session`. States live in `BROWSER_AUTH_DIR` with owner-only
  permissions, and names cannot escape that directory.
- `get_accessibility_tree`: the page (or one element) as an ARIA snapshot in text, with an optional
  depth limit, for reading text-heavy pages without a screenshot.
- `verify_text`, `verify_url`, `verify_value`: assertions that return PASS/FAIL and, on a pass, are
  recorded by `export_test` as `expect()` lines in Python and TypeScript. Password values are never
  recorded.
- Web storage tools `get_storage`, `set_storage`, `clear_storage` (localStorage and sessionStorage
  of the current origin) and `save_pdf` (print the page to the downloads directory). The server now
  has 79 tools.
- A live cursor is drawn for agent mouse actions.
- Codex plugin manifest now declares `composerIcon` (`assets/icon.svg`), as Codex plugin
  directories require.
- `SECURITY.md`, Dependabot configuration, and a Glama manifest (`glama.json`).
- `Dockerfile`: a container image that serves Streamable HTTP on port 8000 with headless Chromium
  (installs `libatomic1`, which Playwright's bundled Node needs on slim images), and the Glama
  score badge in the README.

### Changed

- **Breaking:** `javascript:`, `file:`, `data:`, and `chrome:` URLs (and similar internal
  schemes) are now blocked by the navigation tools. Set `BROWSER_ALLOW_UNSAFE_SCHEMES=true` to
  restore the old behavior.

### Fixed

- `verify_text` counted only the first match, so a hidden first match made it fail for text that
  is present and pass for text that is absent. It now counts visible matches, and the exported
  `to_have_count(0)` does too.

## [0.3.1] - 2026-11-21

### Added

- Listed in the official MCP Registry as `io.github.adityasasidhar/browsercontrol`
  (`server.json`); each tagged release now publishes it after PyPI.
- Codex, OpenCode, Hermes, and OpenClaw install options in the docs.

### Changed

- The browser now opens visibly by default (`BROWSER_HEADLESS` defaults to `false`).
  Set `BROWSER_HEADLESS=true` for servers and CI.
- Clearer PyPI summary, keywords, and Documentation/Changelog links.

### Fixed

- `browsercontrol.__version__` reported `0.1.4`; it and the HAR `creator` version now
  come from the installed package metadata.
- Docs: tool reference wording, mobile tables, keyboard access, and stale contributor,
  release, and version info.

## [0.3.0] - 2026-11-21

### Added

- Python 3.14 support on Linux, macOS, and Windows.
- Attach to the user's own Chrome over CDP (`connect_to_chrome`, `BROWSER_CDP_URL`); detaching never closes it.
- `find(query, role, nth)`: search the whole page, off-screen content, iframes, and shadow DOM included, scroll to a match, and return its element ID.
- `act(steps)`: run several steps in one call and return one screenshot.
- `export_test`: turn a recorded agent session into a pytest-playwright or `@playwright/test` file with verified role/label/text locators; typed passwords become environment variables.
- Structured extraction: `extract_table`, `extract_links`, and selector-schema `extract`.
- New actions: `double_click`, `right_click`, `drag`, key combinations in `press_key`, `wait_for` (text, selector, network idle), `handle_dialog`, and `list_downloads`.
- JS dialogs and downloads are handled automatically and reported as `Notice:` lines in the next response, instead of dialogs being dismissed silently.
- Smart settling after every action (load, network quiet, DOM quiet; `BROWSER_SETTLE_TIMEOUT`) replaces the fixed DOMContentLoaded wait.
- Network control: `mock_route`, `clear_mocks`, `wait_for_response`, `get_request_details` (headers and bodies), and `export_har`.
- Emulation: `list_devices`, `emulate_device`, `set_geolocation`, `set_timezone`, `set_color_scheme`, `throttle_network`, `reset_emulation`.
- Isolated sessions (`create_session`, `switch_session`, `list_sessions`, `close_session`), with captured data kept per session and each MCP client bound to its own session; `BROWSER_ISOLATE_CLIENTS` gives every client one automatically.
- MCP resources for console logs, network traffic, errors, tabs, downloads, sessions, and the action log (`browser://...`).
- Streamable HTTP transport: `browsercontrol --transport http` (also `BROWSER_TRANSPORT`, `BROWSER_HOST`, `BROWSER_PORT`).
- Claude Code plugin and marketplace (`.claude-plugin/`): installs the MCP server and the agent skill together.
- Codex and OpenCode plugin packaging.
- Documentation site rebuilt with VitePress; README rewritten.
- Issue and PR templates, DCO sign-off check, conventional-commit PR title check.
- `Makefile`, max-lines pre-commit check, refreshed pre-commit hooks.
- Reuse an installed Google Chrome when Playwright's Chromium is missing.
- Elements inside cross-origin iframes are now numbered and actionable.
- Framework click targets with no `onclick` attribute (detected by `cursor: pointer`) are numbered.
- Disabled controls are drawn grey and flagged `(disabled)` in the element list.
- Real-browser Set of Marks tests (`tests/test_som_real_browser.py`).

### Fixed

- Actions reach the numbered element itself instead of whatever sits at its centre
  point, so clicks and typing work inside shadow DOM and iframes.
- Stale element IDs (removed or moved since the screenshot) are refused with a fresh
  screenshot instead of acting on the wrong element.
- Element maps are kept per tab; IDs from one tab no longer resolve in another.
- Hidden, transparent, and covered elements are no longer numbered.
- `get_text` reads the live element (full text, or a field's current value) instead
  of the cached 50-character label.
- An element animating back and forth is no longer refused as stale when two
  samples happen to straddle the point where it reverses.

## [0.2.0] - 2026-07-28

### Added

- Configurable Chromium binary and output directories.
- Automated PyPI releases on version tags.
- Documentation site, Spanish README and agent skill.

### Fixed

- Form tool semantics, viewport validation and element labels.
- Upgraded Pillow to 12.3.0 for security advisories.

[Unreleased]: https://github.com/adityasasidhar/browsercontrol/compare/v0.7.0...HEAD
[0.7.0]: https://github.com/adityasasidhar/browsercontrol/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/adityasasidhar/browsercontrol/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/adityasasidhar/browsercontrol/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/adityasasidhar/browsercontrol/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/adityasasidhar/browsercontrol/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/adityasasidhar/browsercontrol/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/adityasasidhar/browsercontrol/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/adityasasidhar/browsercontrol/compare/v0.1.4...v0.2.0
