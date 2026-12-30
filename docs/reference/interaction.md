---
title: Interaction
description: Click, type, press keys, hover, drag, and batch several steps into one call with act.
---

# Interaction

Act on numbered elements. Every tool here returns the current element list, with an annotated screenshot unless the [response mode](/reference/content#set_response_mode) leaves it out. An element [keeps its number](/concepts/set-of-marks#stable-ids) while it stays on the page.

| Tool | Does | Returns |
| --- | --- | --- |
| [`click`](#click) | Click an element by the number shown in the screenshot, or click at x,y. | text + screenshot |
| [`type_text`](#type_text) | Type text into a text field by its ID number, replacing what it holds. | text + screenshot |
| [`press_key`](#press_key) | Press a keyboard key or key combination on the focused element. | text + screenshot |
| [`act`](#act) | Run several steps in one call and return one screenshot at the end. | text + screenshot |
| [`hover`](#hover) | Hover over an element by its ID number. | text + screenshot |
| [`drag`](#drag) | Drag one element and drop it onto another (sortable lists, kanban cards, sliders). | text + screenshot |

## `click` {#click}

Click an element by the number shown in the screenshot, or click at x,y.

```python
click(element_id: int | None = None, button: Literal['left', 'right', 'middle'] = 'left', count: Literal[1, 2, 3] = 1, x: int | None = None, y: int | None = None)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `element_id` | `int \| None` | `None` | The number label shown on the element in the screenshot |
| `button` | `Literal["left", "right", "middle"]` | `"left"` | "left" (default), "right", or "middle" |
| `count` | `Literal[1, 2, 3]` | `1` | 1 for a click, 2 for a double-click, 3 for a triple-click |
| `x` | `int \| None` | `None` | X coordinate in screenshot pixels (with y, instead of element_id) |
| `y` | `int \| None` | `None` | Y coordinate in screenshot pixels (with x, instead of element_id) |

Clicks the numbered element itself, in its frame and through shadow DOM, after scrolling it into view. It never clicks at stored coordinates, so an overlay can't steal the click silently.

- An element that moved or was re-rendered since the screenshot is found again by its [stable ID](/concepts/set-of-marks#stable-ids). A **stale** ID (the element left the page or the view, or changed content) is refused with a fresh screenshot. See [Stale IDs](/concepts/set-of-marks#stale-ids).
- A **disabled** element is refused immediately instead of waiting out the timeout.
- `button="right"` opens a context menu; `count=2` double-clicks (to open an item or select a word), `count=3` triple-clicks.

```text
→ click(5)
Clicked element 5 (button: Sign in)
→ click(5, count=2)
→ click(5, button="right")
```

**Clicking a point.** Give `x` and `y` instead of `element_id` to click a spot that has no number, such as a canvas or a map; for anything numbered, the element form is safer. The point is read off the latest viewport screenshot. Coordinates from a full-page screenshot (`screenshot(full_page=True)`) are relative to the top of the document, not the viewport, so don't pass them here. When screenshots are downscaled ([`BROWSER_IMAGE_MAX_WIDTH`](/reference/configuration#images)), the point is mapped back to the page. Passing both an element and a point, or only one coordinate, is an error.

```text
→ click(x=412, y=230)
```

## `type_text` {#type_text}

Type text into a text field by its ID number, replacing what it holds.

```python
type_text(element_id: int, text: str)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `element_id` | `int` | required | The number label shown on the element |
| `text` | `str` | required | Text to type |

**Replaces** whatever the field holds. To append, read the current value with `get_page_content(format="text", element_id=id)` and type the combined text. Works on inputs, textareas, contenteditable regions, and `textbox`, `searchbox`, and `combobox` widgets. Checkboxes, buttons, dropdowns, and file inputs are refused with the right tool to use instead. Read-only fields are refused at once.

Date and time inputs store ISO values (`2015-04-21`, `22:19`, `2015-04-21T22:19`). Other common forms, such as `04/21/2015`, `April 21, 2015`, or `10:19 PM`, are converted, and the result shows the value entered. A date that could be read two ways, such as `04/05/2015`, is refused.

```text
→ type_text(3, "ada@example.com")
```

## `press_key` {#press_key}

Press a keyboard key or key combination on the focused element.

```python
press_key(key: str)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `key` | `str` | required | Key to press (e.g., "Enter", "Tab", "Escape", "ArrowDown", "Backspace"), or a combination joined with "+" (e.g., "Control+A", "Shift+Tab", "ControlOrMeta+C" for copy on any OS, "Control+Shift+T") |

Presses a key, or a combination joined with `+`, on whatever has focus.

```text
→ press_key("Enter")
→ press_key("Escape")             # close a modal
→ press_key("Control+A")
→ press_key("ControlOrMeta+C")    # copy on any OS
```

## `act` {#act}

Run several steps in one call and return one screenshot at the end.

```python
act(steps: list[dict[str, Any]], stop_on_error: bool = True)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `steps` | `list[dict[str, Any]]` | required | The steps to run in order (at most 25) |
| `stop_on_error` | `bool` | `True` | Stop at the first failing step (default True) |

Runs several steps and returns one screenshot. Element IDs are [stable](/concepts/set-of-marks#stable-ids), so they stay valid while earlier steps change the page; a step whose element is gone (after a navigation, say) fails as stale, so put navigation last. At most 25 steps. `stop_on_error=False` keeps going after a failed step.

| `action` | Fields |
| --- | --- |
| `click`, `double_click`, `right_click` | `element_id`, or `x` and `y` |
| `hover` | `element_id` |
| `type` | `element_id`, `text` |
| `select` | `element_id`, `option` |
| `check` | `element_id`, `checked` (default `true`) |
| `drag` | `element_id` (or `x`, `y`), `target_id` (or `to_x`, `to_y`) |
| `press` | `key` |
| `scroll` | `direction`, `amount` |
| `navigate` | `url` |
| `wait` | `seconds` |
| `wait_for` | `text` or `selector`, `timeout_seconds` |

```text
→ act([{"action": "type", "element_id": 3, "text": "ada@example.com"},
       {"action": "type", "element_id": 4, "text": "hunter2"},
       {"action": "click", "element_id": 5}])
Ran 3 of 3 step(s), 0 failed:
  1. ok: typed 'ada@example.com' into [3]
  2. ok: typed ******* into [4]
  3. ok: clicked [5]
```

## `hover` {#hover}

Hover over an element by its ID number.

```python
hover(element_id: int)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `element_id` | `int` | required | The number label shown on the element |

Moves the pointer over the element, for tooltips, hover menus, and `:hover` styles. The returned screenshot shows what appeared.

## `drag` {#drag}

Drag one element and drop it onto another (sortable lists, kanban cards, sliders).

```python
drag(source_id: int | None = None, target_id: int | None = None, x: int | None = None, y: int | None = None, to_x: int | None = None, to_y: int | None = None)
```

Returns text and a fresh annotated screenshot.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `source_id` | `int \| None` | `None` | The number label of the element to drag |
| `target_id` | `int \| None` | `None` | The number label of the element to drop onto |
| `x` | `int \| None` | `None` | Start X in screenshot pixels (with y, instead of source_id) |
| `y` | `int \| None` | `None` | Start Y in screenshot pixels (with x, instead of source_id) |
| `to_x` | `int \| None` | `None` | Drop X in screenshot pixels (with to_y, instead of target_id) |
| `to_y` | `int \| None` | `None` | Drop Y in screenshot pixels (with to_x, instead of target_id) |

Drags one thing onto another: sortable lists, kanban cards, sliders, canvases, and HTML5 drop zones. Give each end as a number or as a position on the latest viewport screenshot; the two can be mixed. [`find`](/reference/navigation#find) gives the position of anything on screen that has no number.

```text
→ drag(3, 7)
→ drag(x=80, y=155, to_x=80, to_y=126)
→ drag(source_id=4, to_x=300, to_y=90)
```

## See also

- [Fill a form](/recipes/fill-a-form)
- [Forms](/reference/forms)
