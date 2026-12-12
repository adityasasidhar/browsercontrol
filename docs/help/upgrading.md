---
title: Upgrading to 0.6
description: Move from BrowserControl 0.5 to 0.6, where 80 tools become 39. Every old tool name and the call that replaces it.
---

# Upgrading to 0.6

BrowserControl 0.6 has 39 tools instead of 80. Each family of related operations is now one tool, chosen by its arguments: `navigate("back")` instead of `go_back()`, `tabs(action="new")` instead of `create_tab()`, `emulate(device="iPhone 13")` instead of `emulate_device("iPhone 13")`. Agents get a shorter list to read and choose from.

Nothing was removed: every 0.5 tool has a replacement, listed [below](#old-to-new).

::: tip Since 0.6.0
`connect_to_chrome` is now [`connect`](/reference/sessions#connect): `connect(cdp_url=…)` attaches to Chrome, `connect(disconnect=True)` detaches, and `connect(browser="firefox")` [attaches to your Firefox](/recipes/your-firefox). The tables below show the 0.6.0 names.
:::

## Who needs to change anything

- **You only talk to an agent.** Nothing to do. The agent reads the new tool list when it connects.
- **You named tools in a prompt, a skill, or `AGENTS.md`.** Rename them using the [table below](#old-to-new). A call to an old name fails, because the server no longer has that tool.
- **You call tools from code**, for example `session.call_tool("navigate_to", …)` with the [Python SDK](/guide/clients#from-python). Rename the tool and move its arguments.
- **You set `BROWSER_TOOLSETS`** without `emulation`. Viewport resizing moved there from `devtools`; see [Configuration](#configuration).

`act` step names, the `browser://` [resources](/reference/resources), and [`export_test`](/reference/recording#export_test) output are unchanged.

## Old tool to new call {#old-to-new}

Arguments not shown keep their names and defaults. A bare first argument is `action` or the tool's main argument, as in the reference.

### Navigation

| 0.5 | 0.6 |
| --- | --- |
| `navigate_to(url)` | [`navigate(url)`](/reference/navigation#navigate) |
| `go_back()` | `navigate("back")` |
| `go_forward()` | `navigate("forward")` |
| `refresh_page()` | `navigate("reload")` |
| `scroll_to_element(element_id)` | [`scroll(element_id=…)`](/reference/navigation#scroll) |

### Interaction and waiting

| 0.5 | 0.6 |
| --- | --- |
| `double_click(element_id)` | [`click(element_id, count=2)`](/reference/interaction#click) |
| `right_click(element_id)` | `click(element_id, button="right")` |
| `click_at(x, y)` | `click(x=…, y=…)` |
| `wait(seconds=1.0)` | [`wait_for(seconds=…)`](/reference/waiting#wait_for). Give `seconds`: see [behavior changes](#behavior-changes). |

### Assertions

| 0.5 | 0.6 |
| --- | --- |
| `verify_text(text, element_id, present)` | [`verify(text=…, element_id=…, present=…)`](/reference/assertions#verify) |
| `verify_url(pattern)` | `verify(url=pattern)` |
| `verify_value(element_id, expected)` | `verify(value=expected, element_id=…)` |

### Content and extraction

| 0.5 | 0.6 |
| --- | --- |
| `get_text(element_id)` | [`get_page_content(format="text", element_id=…)`](/reference/content#get_page_content) |
| `get_accessibility_tree(element_id, depth)` | `get_page_content(format="aria", element_id=…, depth=…)` |
| `get_page_info()` | `get_page_content(format="info")` |
| `extract_table(element_id, index, output_format)` | [`extract(kind="table", element_id=…, index=…, output_format=…)`](/reference/extraction#extract) |
| `extract_links(contains, limit)` | `extract(kind="links", contains=…, limit=…)` |

`get_page_content()` with no arguments still returns the page as markdown, and `extract(schema=…)` still reads fields by selector.

### Tabs

| 0.5 | 0.6 |
| --- | --- |
| `list_tabs()` | [`tabs()`](/reference/tabs#tabs) or `tabs("list")` |
| `create_tab(url)` | `tabs("new", url=…)` |
| `switch_tab(index)` | `tabs("switch", index=…)` |
| `close_tab(index)` | `tabs("close", index=…)` |

Indexes are still 0-based.

### Sessions

| 0.5 | 0.6 |
| --- | --- |
| `list_sessions()` | [`session()`](/reference/sessions#session) or `session("list")` |
| `create_session(name, device, url, auth_state)` | `session("create", name=…, device=…, url=…, auth_state=…)` |
| `switch_session(name)` | `session("switch", name=…)` |
| `close_session(name)` | `session("close", name=…)` |
| `save_auth_state(name)` | `session("save_auth", name=…)` |
| `list_auth_states()` | `session("list_auth")` |
| `disconnect_chrome()` | [`connect_to_chrome(disconnect=True)`](/reference/sessions#connect) |

### DevTools

| 0.5 | 0.6 |
| --- | --- |
| `get_page_errors()` | [`get_console_logs(errors_only=True)`](/reference/devtools#get_console_logs) |
| `run_in_console(code)` | [`run_javascript(script)`](/reference/content#run_javascript). Wrap statements in a function: see [behavior changes](#behavior-changes). |
| `get_cookies()` | [`cookies()`](/reference/devtools#cookies) or `cookies("get")` |
| `set_cookie(name, value, domain, path)` | `cookies("set", name=…, value=…, domain=…, path=…)` |
| `delete_cookie(name)` | `cookies("delete", name=…)` |
| `clear_cookies()` | `cookies("clear")` |
| `get_storage(kind, key)` | [`storage(kind=…, key=…)`](/reference/devtools#storage) |
| `set_storage(key, value, kind)` | `storage("set", kind=…, key=…, value=…)` |
| `clear_storage(kind, key)` | `storage("clear", kind=…, key=…)` |

### Network

| 0.5 | 0.6 |
| --- | --- |
| `clear_mocks(url_pattern)` | [`mock_route(url_pattern, remove=True)`](/reference/network#mock_route). Omit `url_pattern` to remove every mock. |

### Emulation

| 0.5 | 0.6 |
| --- | --- |
| `set_viewport(width, height)` | [`emulate(width=…, height=…)`](/reference/emulation#emulate) |
| `emulate_device(name)` | `emulate(device=name)` |
| `set_color_scheme(scheme="dark")` | `emulate(color_scheme="dark")` |
| `set_timezone(timezone_id)` | `emulate(timezone=…)` |
| `set_geolocation(latitude, longitude, accuracy)` | `emulate(latitude=…, longitude=…, accuracy=…)` |
| `throttle_network(profile="slow-3g")` | `emulate(network="slow-3g")` |
| `reset_emulation()` | `emulate(reset=True)` |

These now combine in one call, such as `emulate(device="iPhone 13", color_scheme="dark")`, and `emulate()` with no arguments reports what is active.

### Recording

| 0.5 | 0.6 |
| --- | --- |
| `list_recordings()` | [`recording()`](/reference/recording#recording) or `recording("list")` |
| `start_recording(name)` | `recording("start", name=…)` |
| `stop_recording()` | `recording("stop")` |
| `take_snapshot(name)` | `recording("snapshot", name=…)` |

### Tools that kept their names

These 31 tools have the same name and their 0.5 calls still work. Some gained arguments, shown in bold:

`act`, `check_checkbox`, **`click`** (`button`, `count`, `x`, `y`), **`connect_to_chrome`** (`disconnect`), `drag`, `export_har`, `export_test`, **`extract`** (`kind`, plus the table and link arguments), `find`, **`get_console_logs`** (`errors_only`), `get_network_requests`, **`get_page_content`** (`format`, `element_id`, `depth`), `get_page_performance`, `get_request_details`, `handle_dialog`, `hover`, `inspect_element`, `list_devices`, `list_downloads`, **`mock_route`** (`remove`), `press_key`, `run_javascript`, `save_pdf`, `screenshot`, **`scroll`** (`element_id`), `select_option`, `set_response_mode`, `type_text`, `upload_file`, **`wait_for`** (`seconds`), `wait_for_response`.

## Behavior changes {#behavior-changes}

A few calls do something slightly different, beyond the rename.

| Change | What to do |
| --- | --- |
| `wait()` paused 1 second by default. `wait_for()` with no arguments waits for the page to [settle](/concepts/settling) instead. | For a fixed pause, give the time: `wait_for(seconds=1)`. Better, wait for a condition such as `wait_for(text="Saved")`. |
| `run_in_console` ran its code through `eval`, so a list of statements such as `const n = 1; n + 1` worked. `run_javascript` takes an expression or a function. | Wrap statements in a function: `run_javascript("() => { const n = 1; return n + 1; }")`. |
| `run_javascript` returns objects as JSON, and a JavaScript error comes back as `JavaScript error: …` text instead of failing the call. | If you parsed its result, read errors from the text. |
| `get_console_logs()` now includes uncaught page errors as well as console messages. | Use `get_console_logs(errors_only=True)` for errors alone, as `get_page_errors()` returned. |
| `set_color_scheme()` defaulted to `"dark"` and `throttle_network()` to `"slow-3g"`. `emulate()` has no such defaults: with no arguments it only reports. | Give the value: `emulate(color_scheme="dark")`, `emulate(network="slow-3g")`. |
| `clear_mocks()` was its own tool. `mock_route` now both adds and removes. | `mock_route(remove=True)` with no pattern removes every mock. |

## Before and after

An agent session in 0.5:

```text
→ navigate_to("https://example.com/login")
→ emulate_device("iPhone 13")
→ set_color_scheme("dark")
→ create_tab("https://example.com/help")
→ list_tabs()
→ switch_tab(0)
→ go_back()
→ verify_url("*/login*")
```

The same session in 0.6:

```text
→ navigate("https://example.com/login")
→ emulate(device="iPhone 13", color_scheme="dark")
→ tabs("new", url="https://example.com/help")
→ tabs()
→ tabs("switch", index=0)
→ navigate("back")
→ verify(url="*/login*")
```

From Python, the change is the tool name and its arguments:

::: code-group

```python [0.5]
await session.call_tool("navigate_to", {"url": "https://example.com"})
await session.call_tool("double_click", {"element_id": 7})
await session.call_tool("get_page_info", {})
```

```python [0.6]
await session.call_tool("navigate", {"url": "https://example.com"})
await session.call_tool("click", {"element_id": 7, "count": 2})
await session.call_tool("get_page_content", {"format": "info"})
```

:::

## Configuration {#configuration}

[`BROWSER_TOOLSETS`](/reference/configuration#browser_toolsets) keeps the same group names. Viewport resizing (`set_viewport`, now `emulate(width=…, height=…)`) moved from `devtools` to `emulation`, so a list such as `core,devtools` no longer offers it. Add `emulation` if you resize the viewport.

The [navigation policy](/reference/configuration#navigation-policy) also blocks every `chrome-*` and `moz-*` scheme, plus `jar:`, `page-icon:`, and `cached-favicon:`, unless `BROWSER_ALLOW_UNSAFE_SCHEMES=true`.

0.6 also adds Firefox as a second engine. Chromium stays the default; see [`BROWSER_ENGINE`](/reference/configuration#browser_engine).

## Get 0.6

`uvx browsercontrol` may keep running a copy it has cached. Ask for the new version once:

```bash
uvx browsercontrol@latest --help
```

If you installed it yourself, upgrade it:

::: code-group

```bash [uv]
uv tool upgrade browsercontrol
```

```bash [pip]
python -m pip install --upgrade browsercontrol
```

```bash [pipx]
pipx upgrade browsercontrol
```

:::

The Claude Code and Codex plugins run the server that ships with the plugin, so they move to 0.6 when you update the plugin. Start a new session afterwards so the agent reads the new tool list.

## Stay on 0.5.1 for now

If your prompts or scripts aren't ready, pin 0.5.1 and upgrade later. In an `mcpServers` file:

```json
{
  "mcpServers": {
    "browsercontrol": {
      "command": "uvx",
      "args": ["browsercontrol@0.5.1"]
    }
  }
}
```

Or install that version:

::: code-group

```bash [uv]
uv tool install browsercontrol==0.5.1
```

```bash [pip]
python -m pip install "browsercontrol==0.5.1"
```

```bash [pipx]
pipx install "browsercontrol==0.5.1"
```

```bash [Claude Code]
claude mcp add --transport stdio browsercontrol -- uvx browsercontrol@0.5.1
```

:::

With a plugin, leave the plugin un-updated, or remove it and use one of the pinned setups above. The 0.5 docs are in the repository at the [`v0.5.1` tag](https://github.com/adityasasidhar/browsercontrol/tree/v0.5.1/docs).

See the [changelog](/project/changelog) for everything else in 0.6.
