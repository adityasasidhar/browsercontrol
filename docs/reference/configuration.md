---
title: Configuration
description: Every BrowserControl environment variable and command-line flag, with defaults and examples.
---

# Configuration

BrowserControl reads its settings from environment variables once, at startup. Change a value, then restart the server.

## At a glance

| Variable | Default | What it does |
| --- | --- | --- |
| [`BROWSER_ENGINE`](#browser_engine) | `chromium` | Browser to launch, `chromium` or `firefox`. |
| [`BROWSER_HEADLESS`](#browser_headless) | `false` | `true` hides the browser window. |
| [`BROWSER_VIEWPORT_WIDTH`](#viewport) | `1280` | Viewport width in pixels. |
| [`BROWSER_VIEWPORT_HEIGHT`](#viewport) | `720` | Viewport height in pixels. |
| [`BROWSER_TIMEOUT`](#browser_timeout) | `30000` | Navigation timeout, in ms. |
| [`BROWSER_SETTLE_TIMEOUT`](#browser_settle_timeout) | `3000` | How long to wait for the page to settle after each action, in ms. |
| [`BROWSER_USER_DATA_DIR`](#browser_user_data_dir) | `~/.browsercontrol/user_data` | The persistent browser profile. |
| [`BROWSER_EXECUTABLE_PATH`](#browser_executable_path) | — | A specific binary for the selected engine. |
| [`BROWSER_EXTENSION_PATH`](#browser_extension_path) | — | An unpacked extension to load. |
| [`BROWSER_CDP_URL`](#browser_cdp_url) | — | Attach to a running Chrome instead of launching one. |
| [`BROWSER_FIREFOX_PORT`](#browser_firefox_port) | `9233` | Local port the Firefox extension connects to. |
| [`BROWSER_RECORDINGS_DIR`](#paths) | beside the profile | Traces and HAR files. |
| [`BROWSER_SNAPSHOTS_DIR`](#paths) | beside the profile | Snapshots. |
| [`BROWSER_DOWNLOADS_DIR`](#paths) | beside the profile | Downloads. |
| [`BROWSER_AUTH_DIR`](#paths) | beside the profile | Saved login states (`session(action="save_auth")`). |
| [`BROWSER_GENERATED_TESTS_DIR`](#paths) | beside the profile | Tests written by `export_test`. |
| [`BROWSER_TRANSPORT`](#transport) | `stdio` | `stdio`, `http`, or `sse`. |
| [`BROWSER_HOST`](#transport) | `127.0.0.1` | HTTP bind address. |
| [`BROWSER_PORT`](#transport) | `8000` | HTTP port. |
| [`BROWSER_AUTH_TOKEN`](#browser_auth_token) | — | Bearer token required on the `http` and `sse` transports. |
| [`BROWSER_AUTH_TOKENS`](#browser_auth_tokens) | — | Named per-client tokens, `name:token,name:token`; the name identifies the client. |
| [`BROWSER_ISOLATE_CLIENTS`](#browser_isolate_clients) | `false` | One isolated session per MCP client. |
| [`BROWSER_ALLOWED_DOMAINS`](#navigation-policy) | — | Comma-separated domains navigation tools may open (subdomains included). Empty means no restriction. |
| [`BROWSER_ALLOW_UNSAFE_SCHEMES`](#navigation-policy) | `false` | `true` allows `javascript:`, `file:`, `data:`, and `chrome:` URLs. |
| [`BROWSER_RESPONSE_MODE`](#browser_response_mode) | `image` | What tool results carry: `image`, `text`, `diff`, or `none`. |
| [`BROWSER_IMAGE_FORMAT`](#images) | `webp` | Screenshot encoding: `webp`, `jpeg`, or `png`. |
| [`BROWSER_IMAGE_QUALITY`](#images) | `80` | JPEG and WebP quality, 1 to 100. |
| [`BROWSER_IMAGE_MAX_WIDTH`](#images) | `1024` | Downscale screenshots wider than this; `0` keeps the viewport size. |
| [`BROWSER_TOOLSETS`](#browser_toolsets) | all | Comma-separated tool groups to offer, such as `core` or `core,devtools`. |
| [`BROWSER_TOOL_LOADING`](#browser_tool_loading) | `all` | `on-demand` lists only the everyday tools and lets the agent search for the rest. |
| [`LOG_LEVEL`](#log_level) | `INFO` | `DEBUG`, `INFO`, `WARNING`, or `ERROR`. |

## Setting them

In an MCP client, add an `env` object to the server entry:

```json
{
  "mcpServers": {
    "browsercontrol": {
      "command": "uvx",
      "args": ["browsercontrol"],
      "env": {
        "BROWSER_HEADLESS": "true",
        "BROWSER_VIEWPORT_WIDTH": "1440",
        "BROWSER_VIEWPORT_HEIGHT": "900"
      }
    }
  }
}
```

In a shell:

::: code-group

```bash [bash / zsh]
BROWSER_HEADLESS=true browsercontrol
```

```fish [fish]
env BROWSER_HEADLESS=true browsercontrol
```

```powershell [PowerShell]
$env:BROWSER_HEADLESS = "true"; browsercontrol
```

:::

## Command-line flags

```text
browsercontrol [--browser {chromium,firefox}] [--transport {stdio,http,sse}] [--host HOST] [--port PORT] [--isolate-clients]
browsercontrol [--browser {chromium,firefox}] --install-browser [--with-deps]
```

Flags override the matching environment variables. Run `browsercontrol --help` for the list.

`--install-browser` downloads the selected Playwright browser and exits without starting the server. Run it once so the first tool call can use the installed browser immediately. `--with-deps` also installs the browser's system libraries on Linux, which may need `sudo`.

## Browser

### `BROWSER_ENGINE` {#browser_engine}

Choose `chromium` (default) or `firefox`. The `--browser` flag overrides this setting for server startup and `--install-browser`. Firefox requires a Playwright-compatible build and uses a separate profile. CDP attachment, unpacked Chromium extensions, and PDF printing require Chromium. See [Emulation](/reference/emulation) for engine-specific options.

### `BROWSER_HEADLESS` {#browser_headless}

`false` by default: a visible window, so you can watch the agent work. Set `true` for no window, which suits servers and CI. Without a display (a server, CI), a visible browser needs a virtual one such as `xvfb-run browsercontrol`, or set `BROWSER_HEADLESS=true`.

In the visible window, an arrow follows the agent's mouse actions and highlights clicks with a brief ring. The arrow disappears after mouse activity stops and is hidden in tool screenshots.

### `BROWSER_VIEWPORT_WIDTH` and `BROWSER_VIEWPORT_HEIGHT` {#viewport}

The starting viewport, `1280` × `720` by default. Agents can change it while running with [`emulate`](/reference/emulation#emulate) (`width`/`height`, or `device`).

### `BROWSER_TIMEOUT` {#browser_timeout}

How long a navigation may take before it fails, in milliseconds. Default `30000`. While attached to [your own Firefox](/recipes/your-firefox), it is also how long BrowserControl waits for the extension to answer, for example while a dialog blocks the tab.

### `BROWSER_SETTLE_TIMEOUT` {#browser_settle_timeout}

The budget, in milliseconds, for [settling](/concepts/settling) after each action: load, network quiet, DOM quiet. Default `3000`. Lower it on static sites for speed; raise it for slow single-page apps. Running out of budget never fails an action.

### `BROWSER_USER_DATA_DIR` {#browser_user_data_dir}

Base path for the persistent profile, which keeps cookies, `localStorage`, and history. Defaults to `~/.browsercontrol/user_data`. Firefox appends `-firefox` to the directory name, so it defaults to `~/.browsercontrol/user_data-firefox`. Only one running server can use a given profile.

### `BROWSER_EXECUTABLE_PATH` {#browser_executable_path}

A custom binary for the selected engine. Chromium tries Playwright's Chromium, then an installed Google Chrome (with `-chrome` appended to the profile directory name), then downloads Chromium. Firefox uses Playwright's Firefox and downloads it if missing. A custom Firefox executable must be Playwright-compatible.

Set it when Playwright has no Chromium build for your platform:

```bash
BROWSER_EXECUTABLE_PATH=/usr/bin/google-chrome browsercontrol
```

Setting a custom executable makes launch failures refer directly to that binary.

### `BROWSER_EXTENSION_PATH` {#browser_extension_path}

The directory of an unpacked Chromium extension to load. Requires the Chromium engine and uses Playwright's Chromium.

### `BROWSER_CDP_URL` {#browser_cdp_url}

Attach to a Chrome already running with remote debugging, so the agent uses that Chrome's signed-in sites. Requires the Chromium engine. The running Chrome supplies the profile, executable, and extensions. See [Use your own Chrome](/recipes/your-chrome).

```bash
BROWSER_CDP_URL=http://localhost:9222 browsercontrol
```

### `BROWSER_FIREFOX_PORT` {#browser_firefox_port}

The port on `127.0.0.1` where BrowserControl waits for its Firefox extension after [`connect(browser="firefox")`](/reference/sessions#connect). Change it when another program uses 9233, or to run two BrowserControl servers attached to two Firefox profiles, and set the same number under **Settings → Port** in the extension's popup. See [Use your own Firefox](/recipes/your-firefox).

```bash
BROWSER_FIREFOX_PORT=9300 browsercontrol
```

## Results and tokens

Screenshots are most of what an agent pays for in tokens. These settings trade image detail for cost.

### `BROWSER_RESPONSE_MODE` {#browser_response_mode}

What each tool result carries: `image` (annotated screenshot and element list, the default), `text` (element list only), `diff` (a screenshot only when the page changed a lot), or `none` (an element count). Agents can switch per session with [`set_response_mode`](/reference/content#set_response_mode). [`screenshot()`](/reference/content#screenshot) always returns an image.

### Images {#images}

`BROWSER_IMAGE_FORMAT` is `webp` (default), `jpeg`, or `png`. `BROWSER_IMAGE_QUALITY` (default `80`) applies to `webp` and `jpeg`. WebP and JPEG are several times smaller to send than PNG, so results arrive faster. Many models bill images by their pixel size rather than their file size, though, so the format alone doesn't change the token count. Choose `png` for lossless images.

`BROWSER_IMAGE_MAX_WIDTH` (default `1024`) downscales wider screenshots to that width, keeping the aspect ratio, and that is what lowers the token cost of each image. On the default 1280 × 720 viewport it sends 1024 × 576 images, which cost Claude about 35% fewer tokens, with labels and page text still legible. Smaller widths save more, but below about 800 the labels start to cover the text they mark. `0` sends screenshots at the viewport size. Numbered labels are drawn after scaling, so they keep their size. [`click(x=..., y=...)`](/reference/interaction#click) takes coordinates on the image and maps them back to the page.

WebP can't encode an image taller than 16,383 pixels (JPEG: 65,535), so a [full-page screenshot](/reference/content#screenshot) of a very long page is shrunk further to fit.

For full-size, lossless screenshots (the defaults before 0.9.0):

```json
"env": { "BROWSER_IMAGE_FORMAT": "png", "BROWSER_IMAGE_MAX_WIDTH": "0" }
```

### `BROWSER_TOOLSETS` {#browser_toolsets}

Which tool groups the server offers. Every tool definition takes up the agent's context, and models choose better from shorter lists, so offer only what the task needs. Unset or `all` offers every tool.

| Toolset | Tools |
| --- | --- |
| `navigation` | [Navigation](/reference/navigation), including `find` |
| `interaction` | [Interaction](/reference/interaction), including `act` |
| `waiting` | [Waiting and dialogs](/reference/waiting) |
| `assertions` | [Assertions](/reference/assertions) |
| `forms` | [Forms](/reference/forms) |
| `content` | [Content](/reference/content), including `screenshot` and `set_response_mode` |
| `extraction` | [Extraction](/reference/extraction) |
| `tabs` | [Tabs](/reference/tabs) |
| `sessions` | [Sessions](/reference/sessions) |
| `devtools` | [DevTools](/reference/devtools) |
| `network` | [Network](/reference/network) |
| `emulation` | [Emulation](/reference/emulation) |
| `recording` | [Recording](/reference/recording) |

`core` is shorthand for `navigation,interaction,waiting,forms,content,tabs`, enough for most browsing tasks. Combine names, as in `core,extraction`. Unknown names are ignored with a warning. The server's instructions to the agent list only the tools offered.

### `BROWSER_TOOL_LOADING` {#browser_tool_loading}

`all` lists every tool of the offered toolsets. `on-demand` lists 13 everyday tools (such as `navigate`, `click`, `type_text`, `act`, `find`, and `screenshot`) plus two more:

- `search_tools(query)` returns the parameters of the unlisted tools that match.
- `call_tool(name, arguments)` runs one of them.

The tool definitions take up about two thirds less context, and every tool stays available. A rarely used tool costs an extra step the first time the agent looks it up. To remove tools instead of hiding them, use [`BROWSER_TOOLSETS`](#browser_toolsets); the two work together.

Some clients, such as Claude Code and OpenCode, can already load MCP tools on demand. Leave this at `all` there.

## Files {#paths}

| Variable | Default | Holds |
| --- | --- | --- |
| `BROWSER_RECORDINGS_DIR` | `~/.browsercontrol/recordings` | Playwright traces and HAR exports |
| `BROWSER_SNAPSHOTS_DIR` | `~/.browsercontrol/snapshots` | `recording(action="snapshot")` PNG and HTML |
| `BROWSER_DOWNLOADS_DIR` | `~/.browsercontrol/downloads` | Downloads (never overwritten) |
| `BROWSER_AUTH_DIR` | `~/.browsercontrol/auth` | Saved login states; contains session tokens |
| `BROWSER_GENERATED_TESTS_DIR` | `~/.browsercontrol/generated_tests` | `export_test` output |

Each default sits beside the profile directory, so moving `BROWSER_USER_DATA_DIR` moves them too unless you set them yourself.

## Server

### `BROWSER_TRANSPORT`, `BROWSER_HOST`, `BROWSER_PORT` {#transport}

`stdio` (the default) is for clients that launch the server themselves. `http` serves Streamable HTTP at `http://BROWSER_HOST:BROWSER_PORT/mcp` so several clients can share one browser; `sse` is the older HTTP transport. The flags `--transport`, `--host`, and `--port` do the same. See [Share over HTTP](/guide/http).

::: danger No authentication unless you set a token
Anyone who can reach the port controls the browser and its signed-in sessions. The default host is `127.0.0.1`, and the server warns if you bind anywhere else, saying whether `BROWSER_AUTH_TOKEN` is set. See below.
:::

### `BROWSER_AUTH_TOKEN` {#browser_auth_token}

A secret that clients must send as `Authorization: Bearer <token>` on the `http` and `sse` transports. Requests without it, or with a different token, get `401 Unauthorized`; the comparison is constant-time. Unset (the default) means no authentication. `stdio` is unaffected.

```bash
BROWSER_AUTH_TOKEN="$(openssl rand -hex 32)" browsercontrol --transport http
```

It is an environment variable only, with no command-line flag, so the token does not appear in process lists. The token travels in clear text over plain HTTP: off loopback, put a TLS proxy in front. See [Share over HTTP](/guide/http#authenticate-clients).

### `BROWSER_AUTH_TOKENS` {#browser_auth_tokens}

One token per client, as comma-separated `name:token` pairs. Any listed token is accepted (each is compared in constant time), and its name identifies the client, so [`BROWSER_ISOLATE_CLIENTS`](#browser_isolate_clients) can give each one its own session on the current MCP protocol. Names may use letters, digits, `.`, `_`, and `-` (up to 64 characters); a token may contain `:` but not `,`. Malformed entries, repeated names, and repeated tokens are skipped with a warning that never includes the token. It works alongside `BROWSER_AUTH_TOKEN`, and like it is environment-only.

```bash
BROWSER_AUTH_TOKENS="alice:$(openssl rand -hex 32),bob:$(openssl rand -hex 32)" \
  browsercontrol --transport http --isolate-clients
```

## Navigation policy {#navigation-policy}

Limits what the navigation tools (`navigate`, the `navigate` step of `act`, `tabs(action="new")`, and the `url` of `session(action="create")`) will open.

### `BROWSER_ALLOWED_DOMAINS`

Comma-separated domains, for example `example.com,docs.python.org`. Only those hosts and their subdomains can be opened (`example.com` allows `www.example.com`, not `notexample.com`). Ports and a leading `*.` are ignored, and an IP address matches only itself. Empty or unset (the default) means no restriction. Anything else is refused with an error that names the URL and this setting.

```bash
BROWSER_ALLOWED_DOMAINS=example.com,localhost browsercontrol
```

### `BROWSER_ALLOW_UNSAFE_SCHEMES`

By default `javascript:`, `file:`, `data:`, and `chrome:` URLs (plus every `chrome-*:` and `moz-*:` scheme such as `chrome-extension:` and `moz-extension:`, Firefox's `jar:` (which reads files inside a local archive), `resource:`, `page-icon:`, `cached-favicon:`, `devtools:`, `view-source:`, `blob:`, `filesystem:`, and `about:` pages other than `about:blank`) are refused, whatever the allowlist. Set `true` to allow them. With `BROWSER_ALLOWED_DOMAINS` set, they are still refused unless they name an allowed host.

::: warning A guardrail, not a sandbox
The policy checks the URLs the agent passes to navigation tools. It does not stop links the agent clicks, redirects a page performs, or JavaScript the agent runs from navigating elsewhere. `connect` takes a debugging address, not a page URL, and is not covered.
:::

### `BROWSER_ISOLATE_CLIENTS` {#browser_isolate_clients}

`true` (or `--isolate-clients`) gives every MCP client its own isolated session on its first tool call, so agents sharing a server never see each other's cookies, tabs, or traffic.

Over HTTP, clients on the current MCP protocol (2026-07-28) are told apart only by their named token from [`BROWSER_AUTH_TOKENS`](#browser_auth_tokens); without one they share a session, and the server warns at startup. Clients on the older session-based protocol are told apart by their session id. See [how the server tells clients apart](/concepts/sessions#client-identity).

### `LOG_LEVEL` {#log_level}

How much the server logs: `DEBUG`, `INFO` (default), `WARNING`, or `ERROR`. Logs go to stderr, which most clients show in their MCP log. `DEBUG` is the level to attach to a bug report.
