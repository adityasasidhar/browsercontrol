---
title: Content
description: Read the page as Markdown, ARIA, or one element's text, run JavaScript, take screenshots, and choose how much each result shows.
---

# Content

Read what's on the page, and take screenshots on demand.

| Tool | Does | Returns |
| --- | --- | --- |
| [`get_page_content`](#get_page_content) | Read the page as text. | text, or text + screenshot |
| [`screenshot`](#screenshot) | Take a screenshot of the page. | text + screenshot |
| [`set_response_mode`](#set_response_mode) | Choose how much each tool result shows, to save tokens. Applies to this session. | text |
| [`run_javascript`](#run_javascript) | Run JavaScript in the page and return its result (objects as JSON). | text + screenshot |
| [`save_pdf`](#save_pdf) | Save the current page as a PDF in the downloads directory (needs headless Chromium). | text |

## `get_page_content` {#get_page_content}

Read the page as text.

```python
get_page_content(format: Literal['markdown', 'text', 'aria', 'info'] = 'markdown', element_id: int | None = None, depth: int | None = None)
```

Returns text, or text and a fresh annotated screenshot, depending on the action (see below).

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `format` | `Literal["markdown", "text", "aria", "info"]` | `"markdown"` | "markdown" (default), "text", "aria", or "info" |
| `element_id` | `int \| None` | `None` | The element to read, for "text" and "aria"; omit for the whole page |
| `depth` | `int \| None` | `None` | For "aria": maximum nesting depth to include; omit for the full tree |

| `format` | Returns |
| --- | --- |
| `markdown` | The page as Markdown, with scripts and styles stripped, cut off at 30,000 characters, plus the annotated screenshot if the page changed since the last one (a new URL, or elements added, removed, moved, resized, or relabelled). |
| `text` | The visible text of the page, or the full, current text of `element_id`, read from the live element, so it is the whole text rather than the 40-character label from the element list (up to 10,000 characters). Form fields return their current value. In [your own Firefox](/recipes/your-firefox), the whole page's text is converted from its HTML, so it can include hidden text. Text only. |
| `aria` | Playwright's YAML-like ARIA snapshot of the page, or of `element_id`: roles, accessible names, and text, nested as the page is (up to 20,000 characters; pass `depth` or `element_id` to narrow a larger tree). It is much cheaper than a screenshot, so use it to read text-heavy pages or to find headings, landmarks, and form controls before acting. Element IDs still come from the annotated screenshot. Text only. |
| `info` | Just the page title and URL. Text only. |

For structured data, use [`extract`](/reference/extraction).

```text
→ get_page_content()
→ get_page_content(format="text", element_id=12)
→ get_page_content(format="aria", depth=3)
→ get_page_content(format="info")
Title: Python (programming language) - Wikipedia
URL: https://en.wikipedia.org/wiki/Python_(programming_language)
```

## `screenshot` {#screenshot}

Take a screenshot of the page.

```python
screenshot(annotate: bool = True, full_page: bool = False)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `annotate` | `bool` | `True` | If True, overlay numbered element markers (default). If False, clean screenshot. |
| `full_page` | `bool` | `False` | If True, capture the full scrollable page. |

| Call | Result |
| --- | --- |
| `screenshot()` | Annotated viewport, with a new element map |
| `screenshot(annotate=False)` | Clean viewport, for sharing |
| `screenshot(annotate=False, full_page=True)` | Clean image of the whole scrollable page |

Full-page screenshots are never annotated, even with `annotate=True`. Use them to review layout, not to find numbers.

`screenshot()` always returns an image, whatever the [response mode](#set_response_mode). Images use the [image settings](/reference/configuration#images).

## `set_response_mode` {#set_response_mode}

Choose how much each tool result shows, to save tokens. Applies to this session.

```python
set_response_mode(mode: str)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `mode` | `str` | required | `image`, `text`, `diff`, `none`, or `default` for the server's [`BROWSER_RESPONSE_MODE`](/reference/configuration#browser_response_mode). |

The screenshot is the most expensive part of a tool result. The mode decides whether results carry it:

| Mode | Each result carries |
| --- | --- |
| `image` | The annotated screenshot and the element list (up to 30 elements). The default. |
| `text` | The URL and the element list (up to 100 elements), no image. |
| `diff` | A screenshot when the page is new or more than half the elements appeared or disappeared; otherwise only the changes: new elements (`+`), gone ones (`-`), and a count of the rest, which keep their [stable IDs](/concepts/set-of-marks#stable-ids). |
| `none` | Only the number of elements. |

Element IDs work the same in every mode, and an element keeps its number across results, so `click(7)` acts on the element shown as 7 earlier. Call [`screenshot()`](#screenshot) whenever you need to look: it always returns an image.

## `run_javascript` {#run_javascript}

Run JavaScript in the page and return its result (objects as JSON).

```python
run_javascript(script: str)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `script` | `str` | required | JavaScript code to run, e.g. "document.title" or "() => window.myApp.state" |

Evaluates JavaScript in the page and returns the result. A fresh screenshot comes with it only if the interactive elements changed (appeared, disappeared, moved, or were relabelled) since the last one; call `screenshot()` to see other changes. Positions measured in JavaScript are page pixels, so when screenshots are downscaled the result says what to multiply them by for `click(x, y)`. Objects and arrays come back as JSON, `null` and `undefined` as `undefined`, and a promise is awaited. A JavaScript error comes back as `JavaScript error: …` text rather than failing the call. Use it to read state, inspect variables, or debug; for acting on the page, numbered tools are safer.

```text
→ run_javascript("document.title")
→ run_javascript("[...document.querySelectorAll('img')].length")
→ run_javascript("({user: window.app.user, flags: window.app.flags})")
```

## `save_pdf` {#save_pdf}

Save the current page as a PDF in the downloads directory (needs headless Chromium).

```python
save_pdf(file_name: str | None = None, landscape: bool = False, print_background: bool = True)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `file_name` | `str \| None` | `None` | File name for the PDF (directories are stripped). Defaults to the page title. |
| `landscape` | `bool` | `False` | Print in landscape orientation. |
| `print_background` | `bool` | `True` | Include background colors and images. |

Saves into `BROWSER_DOWNLOADS_DIR`, adds `.pdf` if missing, and never overwrites an existing file (it appends ` (1)`, ` (2)`, ...). Returns the saved path and size. Chromium only prints PDFs headless, so with a visible browser it fails and asks you to restart with `BROWSER_HEADLESS=true`.

## See also

- [Extraction](/reference/extraction)
- [Research a question](/recipes/research)
