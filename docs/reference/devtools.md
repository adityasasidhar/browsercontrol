---
title: DevTools
description: Console logs and page errors, network requests, element inspection, performance, cookies, and web storage.
---

# DevTools

What the browser's developer tools would show you. Logs and requests are captured per session from the moment a tab opens.

| Tool | Does | Returns |
| --- | --- | --- |
| [`get_console_logs`](#get_console_logs) | Get the browser console logs (errors, warnings, info, log) and uncaught page errors. | text |
| [`get_network_requests`](#get_network_requests) | Get captured network requests (API calls, resources, etc.). | text |
| [`inspect_element`](#inspect_element) | Inspect an element to get its computed styles, dimensions, and properties. | text |
| [`get_page_performance`](#get_page_performance) | Get page performance metrics (load time, Core Web Vitals). | text |
| [`cookies`](#cookies) | Read or change the session's cookies. | text |
| [`storage`](#storage) | Read or change localStorage or sessionStorage for the current page's origin. | text |

## `get_console_logs` {#get_console_logs}

Get the browser console logs (errors, warnings, info, log) and uncaught page errors.

```python
get_console_logs(clear: bool = False, errors_only: bool = False)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `clear` | `bool` | `False` | If True, clear the captured console logs after returning them |
| `errors_only` | `bool` | `False` | Only return uncaught JavaScript errors (with the first stack line) |

The last 50 console messages with their level and source, then the uncaught exceptions with the first line of their stack. `clear=True` empties the console buffer after reading, so the next call shows only new messages. `errors_only=True` returns just the uncaught exceptions.

```text
Console Logs:
[ERROR] Uncaught TypeError: items is undefined (http://localhost:3000/app.js:42:15)
[WARNING] Each child in a list should have a unique "key" prop.

Page Errors:
 TypeError: Cannot read properties of undefined (reading 'map')
   at UserList (http://localhost:3000/src/UserList.tsx:14:22)
```

To evaluate JavaScript like the DevTools console, use [`run_javascript`](/reference/content#run_javascript).

## `get_network_requests` {#get_network_requests}

Get captured network requests (API calls, resources, etc.).

```python
get_network_requests(num_requests: int | None = None, clear: bool = False)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `num_requests` | `int \| None` | `None` | Number of recent requests to return. Defaults to 30. |
| `clear` | `bool` | `False` | If True, clear the captured requests after returning them |

The most recent requests (30 by default), each with an `#id` to pass to [`get_request_details`](/reference/network#get_request_details). `clear=True` empties the buffer.

```text
Network Requests:
#12 GET https://api.example.com/users -> 200 (142ms)
#13 POST https://api.example.com/login -> 401 (89ms)
```

## `inspect_element` {#inspect_element}

Inspect an element to get its computed styles, dimensions, and properties.

```python
inspect_element(element_id: int)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `element_id` | `int` | required | The number label of the element to inspect |

Tag, id, classes, text, value, size, position, center on the screenshot (as `click(x, y)` takes it), and key computed styles: what the browser actually rendered. Useful for "why is this invisible?" or "why did my click miss?".

## `get_page_performance` {#get_page_performance}

Get page performance metrics (load time, Core Web Vitals).

```python
get_page_performance()
```

Returns text only.

Time to first byte, first contentful paint, DOMContentLoaded and load timings, resource count, and JS heap size.

## `cookies` {#cookies}

Read or change the session's cookies.

```python
cookies(action: Literal['get', 'set', 'delete', 'clear'] = 'get', name: str | None = None, value: str | None = None, domain: str | None = None, path: str = '/')
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `action` | `Literal["get", "set", "delete", "clear"]` | `"get"` | "get" (default), "set", "delete", or "clear" |
| `name` | `str \| None` | `None` | Cookie name, for "set" and "delete" |
| `value` | `str \| None` | `None` | Cookie value, for "set" |
| `domain` | `str \| None` | `None` | Cookie domain, for "set" (defaults to the current page's domain) |
| `path` | `str` | `"/"` | Cookie path, for "set" (default "/") |

| `action` | Does |
| --- | --- |
| `get` | All cookies in the current session, with their domains. The default. |
| `set` | Sets cookie `name` to `value`. Without `domain`, it uses the current page's domain. |
| `delete` | Deletes every cookie called `name`, across all domains in the session. |
| `clear` | Deletes every cookie in the session. |

```text
→ cookies()
→ cookies("set", name="theme", value="dark")
→ cookies("delete", name="session_id")
```

## `storage` {#storage}

Read or change localStorage or sessionStorage for the current page's origin.

```python
storage(action: Literal['get', 'set', 'clear'] = 'get', kind: Literal['local', 'session'] = 'local', key: str | None = None, value: str | None = None)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `action` | `Literal["get", "set", "clear"]` | `"get"` | "get" (default), "set", or "clear" |
| `kind` | `Literal["local", "session"]` | `"local"` | "local" for localStorage (default) or "session" for sessionStorage |
| `key` | `str \| None` | `None` | The key to read, set, or remove |
| `value` | `str \| None` | `None` | String value to store, for "set" |

Only touches the current origin's storage; use [`cookies`](#cookies) for cookies. Pages without storage access, such as `about:blank`, return a clear error.

| `action` | Does |
| --- | --- |
| `get` | Without `key`, lists every key with its value cut to 100 characters, prefixed by the origin and a count. With `key`, returns the full value or says the key is missing. The default. |
| `set` | Stores `value` under `key`. The page's own scripts see the change immediately; reload if the app only reads storage on load. |
| `clear` | Removes `key`, or every key when `key` is omitted. |

```text
→ storage()
→ storage("set", key="feature_flags", value='{"beta": true}')
→ storage("clear", kind="session")
```

## See also

- [Debug a web app](/recipes/debug)
- [Network](/reference/network)
