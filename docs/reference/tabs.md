---
title: Tabs
description: Open, list, switch between, and close tabs.
---

# Tabs {#tabs-page}

Tabs belong to the current [session](/concepts/sessions) and share its cookies. Each keeps its own element map. Indexes start at 0.

| Tool | Does | Returns |
| --- | --- | --- |
| [`tabs`](#tabs) | List, open, switch, or close tabs. | text, or text + screenshot |

## `tabs` {#tabs}

List, open, switch, or close tabs.

```python
tabs(action: Literal['list', 'new', 'switch', 'close'] = 'list', index: int | None = None, url: str | None = None)
```

Returns text, or text and a fresh annotated screenshot, depending on the action (see below).

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `action` | `Literal["list", "new", "switch", "close"]` | `"list"` | "list" (default), "new", "switch", or "close" |
| `index` | `int \| None` | `None` | The 0-based tab index, for "switch" and "close" |
| `url` | `str \| None` | `None` | URL to open, for "new" |

| `action` | Does | Returns |
| --- | --- | --- |
| `list` | Lists the open tabs with their indexes, titles, and URLs. `*` marks the active tab. | text |
| `new` | Opens a tab, at `url` if given (else blank), and switches to it. The URL goes through the same [navigation policy](/reference/configuration#navigation-policy) as `navigate`. | text + screenshot |
| `switch` | Focuses tab `index` and returns its screenshot and element map. | text + screenshot |
| `close` | Closes tab `index`. Closing the active tab switches to another open one, and the indexes after it shift down by one. If it was the last tab, a new blank one opens; in your own Firefox, no tab is left to act on. | text + screenshot |

`switch` and `close` need `index`.

```text
→ tabs()
Open Tabs:
  [0] GitHub - https://github.com
* [1] Hacker News - https://news.ycombinator.com

→ tabs("new", url="https://example.com")
→ tabs("switch", index=0)
→ tabs("close", index=1)
```

## See also

- [Work across tabs](/recipes/tabs)
