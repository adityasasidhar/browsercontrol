---
title: Navigation
description: Open URLs, move through history, scroll, and find anything on the page.
---

# Navigation

Open pages, move through history, scroll, and search the whole page for the element you want.

| Tool | Does | Returns |
| --- | --- | --- |
| [`navigate`](#navigate) | Open a URL, or move through history. Returns the annotated screenshot. | text + screenshot |
| [`find`](#find) | Search the whole page, including content scrolled out of view, and scroll to a match. | text + screenshot |
| [`scroll`](#scroll) | Scroll the page, or bring one element into view. | text + screenshot |

## `navigate` {#navigate}

Open a URL, or move through history. Returns the annotated screenshot.

```python
navigate(url: str)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `url` | `str` | required | The URL to open, or "back", "forward", or "reload" to go back, go forward, or refresh the current page. |

Opens the URL in the current tab and waits for it to settle. `http`, `https`, and `about:blank` URLs work. `javascript:`, `file:`, `data:`, and `chrome:` URLs are blocked unless [`BROWSER_ALLOW_UNSAFE_SCHEMES`](/reference/configuration#navigation-policy) is `true`, and when [`BROWSER_ALLOWED_DOMAINS`](/reference/configuration#navigation-policy) is set, so is any host outside it. A blocked URL returns an error that names the URL and the setting. In Chromium (not Firefox), if a `localhost` URL refuses the connection, it retries with `127.0.0.1`. Navigation times out after [`BROWSER_TIMEOUT`](/reference/configuration#browser_timeout) (30 s).

Three words move through the tab's history instead (case doesn't matter):

| `url` | Does |
| --- | --- |
| `back` | Goes back one entry in the tab's history. |
| `forward` | Goes forward one entry. |
| `reload` | Reloads the current page and waits for it to settle. |

```text
→ navigate("https://news.ycombinator.com")
→ navigate("http://localhost:3000")
→ navigate("back")
→ navigate("reload")
```

## `find` {#find}

Search the whole page, including content scrolled out of view, and scroll to a match.

```python
find(query: str, role: str | None = None, nth: int = 1)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `query` | `str` | required | Text to look for (case-insensitive substring) |
| `role` | `str \| None` | `None` | Optional ARIA role to restrict matches to |
| `nth` | `int` | `1` | Which match to scroll to, 1-based (default 1) |

Searches visible text, form labels, ARIA labels, placeholders, titles, alt text, and non-password field values across frames and open shadow roots. Exact matches come first, including when the exact match is off screen or in another frame. `nth` chooses among the first 50 ranked matches. The result lists up to 15 of these, always including the chosen match and its number when available. A match inside a button maps to the button.

```text
→ find("Delete account")
Found 2 match(es) for 'Delete account'; scrolled to match 1.
  1. button 'Delete account' -> element [14]  <- scrolled here
  2. h2 'Delete account' -> off-screen; find('Delete account', nth=2) scrolls to it
```

A match on screen that has no number is listed with its position, to pass to `click` or `drag` as `x` and `y`.

Use `find("Billing email", role="textbox")` to find a field by its label or `find("", role="button")` to browse buttons.

## `scroll` {#scroll}

Scroll the page, or bring one element into view.

```python
scroll(direction: Literal['up', 'down', 'left', 'right', 'top', 'bottom'] = 'down', amount: str = 'medium', element_id: int | None = None)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `direction` | `Literal["up", "down", "left", "right", "top", "bottom"]` | `"down"` | "up", "down", "left", or "right"; "top" and "bottom" go straight there, whatever the amount |
| `amount` | `str` | `"medium"` | "small" (100px), "medium" (400px), "large" (800px), "page" (720px, one default viewport height), "top", "bottom", or pixels like "500" |
| `element_id` | `int \| None` | `None` | Scroll this element (number label) into the middle of the viewport instead; direction and amount are ignored |

| `amount` | Distance |
| --- | --- |
| `small` | 100 px |
| `medium` | 400 px |
| `large` | 800 px |
| `page` | 720 px |
| `top`, `bottom` | Jump to the top or bottom |
| `"500"` | Exactly that many pixels |

```text
→ scroll()                    # 400 px down
→ scroll("up", "small")
→ scroll("down", "bottom")
```

When the page itself cannot scroll that way, the largest scrollable panel on screen moves instead, and a named amount is kept below the panel's own size so nothing is skipped. The result says which panel moved, or that nothing on screen could scroll. In [your own Firefox](/recipes/your-firefox), the scrollable box in the middle of the viewport moves, else the page; the amount isn't reduced to fit the box, and the result doesn't say which one moved.

With `element_id`, it scrolls that element into the middle of the viewport instead, which also works inside nested scroll containers; `direction` and `amount` are ignored. To reach something that has no number yet, use [`find`](#find).

```text
→ scroll(element_id=42)
```

## See also

- [Research a question](/recipes/research)
- [Set of Marks](/concepts/set-of-marks)
