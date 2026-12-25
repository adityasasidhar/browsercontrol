---
title: Recording
description: Playwright traces, snapshots, and exporting a session as a Playwright test.
---

# Recording {#recording-page}

Keep a record of what happened. Traces go to `~/.browsercontrol/recordings`, snapshots to `~/.browsercontrol/snapshots`, and tests to `~/.browsercontrol/generated_tests`; see [Configuration](/reference/configuration#paths) to move them.

| Tool | Does | Returns |
| --- | --- | --- |
| [`recording`](#recording) | Record the session as a Playwright trace, or save snapshots. | text |
| [`export_test`](#export_test) | Turn the actions taken so far into a replayable Playwright test file. | text |

## `recording` {#recording}

Record the session as a Playwright trace, or save snapshots.

```python
recording(action: Literal['start', 'stop', 'snapshot', 'list'] = 'list', name: str = '')
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `action` | `Literal["start", "stop", "snapshot", "list"]` | `"list"` | "start", "stop", "snapshot", or "list" (default) |
| `name` | `str` | `""` | For "start" and "snapshot": a file name (default: timestamp) |

| `action` | Does |
| --- | --- |
| `start` | Starts a Playwright trace and restarts the action log, so `export_test` afterwards covers exactly this recording. |
| `stop` | Saves the trace and returns its path and the command to open it. |
| `snapshot` | Saves a PNG screenshot and the page's HTML (with BrowserControl's markers removed) under `name`. |
| `list` | Lists recent traces and snapshots with their paths. The default. |

Without a `name`, `start` and `snapshot` use a timestamp.

```text
→ recording("start", "checkout")
Recording started: checkout.zip
Call recording(action='stop') when done.
→ recording("stop")
Recording saved: /home/me/.browsercontrol/recordings/checkout.zip
View with: npx playwright show-trace /home/me/.browsercontrol/recordings/checkout.zip
```

## `export_test` {#export_test}

Turn the actions taken so far into a replayable Playwright test file.

```python
export_test(name: str = '', language: Literal['python', 'typescript'] = 'python', clear: bool = False)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `name` | `str` | `""` | Test name and file name (default: timestamp) |
| `language` | `Literal["python", "typescript"]` | `"python"` | "python" (pytest-playwright) or "typescript" (@playwright/test) |
| `clear` | `bool` | `False` | Empty the action log afterwards, to start the next test fresh |

Writes the actions so far (since the session started, or since `recording("start")`) as a test file, and returns its path, the command to run it, and the code. `language` is `python` (pytest-playwright, `test_<name>.py`) or `typescript` (`@playwright/test`, `<name>.spec.ts`). `clear=True` empties the action log afterwards.

```python
def test_checkout(page: Page) -> None:
    page.goto("https://shop.test/")
    page.get_by_role("textbox", name="Email", exact=True).fill("ada@example.com")
    page.get_by_label("Password", exact=True).fill(os.environ["BC_SECRET_1"])
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Pay", exact=True).click()
    expect(page.get_by_text("Order confirmed").first).to_be_visible()
```

Elements are located by test id, role and name, label, placeholder, or text, falling back to a CSS path, each checked against the live page. Covers navigation, clicks (also at `x`, `y`), hovers, typing, keys, selects, checkboxes, uploads, drags, scrolls, pauses, waits for text, `verify` checks, dialog answers, request mocks and their removal, tabs, and `emulate` settings. Some settings become comments: a timezone and a device's user agent and touch input, because Playwright sets them only when it creates a context, and network throttling, because it needs a Chromium CDP session. Typed passwords become `BC_SECRET_n` environment variables. Review the file before committing.

## See also

- [Record & export tests](/recipes/record-tests)
