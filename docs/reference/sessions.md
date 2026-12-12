---
title: Sessions
description: Attach to your own Chrome over CDP or your own Firefox, and create, switch, list, and close isolated sessions.
---

# Sessions

Choose which browser and which context the agent works in. See [Sessions & profiles](/concepts/sessions) for the model.

| Tool | Does | Returns |
| --- | --- | --- |
| [`connect`](#connect) | Attach to the user's own browser, so the agent works with their logged-in sessions. | text + screenshot, or text |
| [`session`](#session) | Manage browser sessions: isolated contexts with their own cookies, storage, and tabs. | text, or text + screenshot |

## `connect` {#connect}

Attach to the user's own browser, so the agent works with their logged-in sessions.

```python
connect(browser: Literal['chrome', 'firefox'] = 'chrome', cdp_url: str = 'http://localhost:9222', disconnect: bool = False)
```

Returns text and a fresh annotated screenshot. Firefox returns text only until a tab is shared.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `browser` | `"chrome" \| "firefox"` | `"chrome"` | `"chrome"` (over CDP) or `"firefox"` (through the extension) |
| `cdp_url` | `str` | `"http://localhost:9222"` | Chrome's remote debugging endpoint (default `http://localhost:9222`); only for `browser="chrome"` |
| `disconnect` | `bool` | `False` | Detach from whichever browser is attached (leaving it open) and go back to BrowserControl's own browser |

**Chrome.** Attaches over the Chrome DevTools Protocol to a Chrome started with `--remote-debugging-port`. Requires the Chromium engine. The agent works in a new tab of that Chrome; [`tabs`](/reference/tabs#tabs) reaches the others. To attach at startup, set [`BROWSER_CDP_URL`](/reference/configuration#browser_cdp_url).

**Firefox.** Attaches to the user's Firefox through the BrowserControl extension, whatever `BROWSER_ENGINE` is. The first time, the result shows a pairing code for the user to type into the extension; after that, the agent works in the tab the user shares with **Share this tab**. Only the tools that work in Firefox are available while attached; the others return an error that lists them. See [Use your own Firefox](/recipes/your-firefox).

`disconnect=True` detaches from either browser, leaving it open, and returns to the browser BrowserControl manages; it never closes your browser.

::: warning
Chrome 136 and later ignore `--remote-debugging-port` on the default profile, so start Chrome with a separate `--user-data-dir`. See [Use your own Chrome](/recipes/your-chrome).
:::

## `session` {#session}

Manage browser sessions: isolated contexts with their own cookies, storage, and tabs.

```python
session(action: Literal['list', 'create', 'switch', 'close', 'save_auth', 'list_auth'] = 'list', name: str | None = None, device: str | None = None, url: str | None = None, auth_state: str | None = None)
```

Returns text, or text and a fresh annotated screenshot, depending on the action (see below).

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `action` | `Literal["list", "create", "switch", "close", "save_auth", "list_auth"]` | `"list"` | "list" (default), "create", "switch", "close", "save_auth", or "list_auth" |
| `name` | `str \| None` | `None` | The session name (create, switch, close) or saved-state name (save_auth; letters, digits, '.', '_', '-') |
| `device` | `str \| None` | `None` | For "create": a device to emulate (mobile layout requires Chromium) |
| `url` | `str \| None` | `None` | For "create": a URL to open in the new session |
| `auth_state` | `str \| None` | `None` | For "create": a saved login state to load |

| `action` | Does | Returns |
| --- | --- | --- |
| `list` | Lists sessions, their tabs, and which one is current. | text |
| `create` | Opens a fresh context called `name`, with no shared cookies, storage, or tabs, and switches to it. With `device`, the context uses the device's settings from launch. Chromium supports mobile page layout emulation. With `url`, it opens that page (subject to the [navigation policy](/reference/configuration#navigation-policy)). With `auth_state`, the context starts with the cookies and storage from a `save_auth` file, so it is already signed in. Sessions live in memory and are lost when closed. | text + screenshot |
| `switch` | Makes session `name` current. `"default"` is the persistent profile, or your Chrome when attached. With several clients on one server, each client keeps its own choice. | text + screenshot |
| `close` | Closes isolated session `name` and discards its cookies and tabs. The default session can't be closed. | text |
| `save_auth` | Writes Playwright storage state for the current session to `BROWSER_AUTH_DIR/<name>.json` (owner-only permissions), overwriting a previous save of the same name. | text |
| `list_auth` | Lists the saved states in `BROWSER_AUTH_DIR` with their cookie and origin counts. | text |

Every action but `list` and `list_auth` needs `name`.

**Saved logins.** Log in once in any session, save it with `save_auth`, then start isolated sessions already signed in. The file holds session tokens, so treat it like a password.

```text
→ session("save_auth", "admin")
Saved auth state 'admin' to /home/me/.browsercontrol/auth/admin.json
  4 cookie(s); storage for 1 origin(s): https://app.example.com
Load it with session(action="create", name=..., auth_state='admin').

→ session("create", "admin-view", auth_state="admin", url="https://app.example.com")
→ session("switch", "default")
→ session("close", "admin-view")
```

## See also

- [Use your own Chrome](/recipes/your-chrome)
- [Use your own Firefox](/recipes/your-firefox)
- [Share over HTTP](/guide/http)
