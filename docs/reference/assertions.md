---
title: Assertions
description: Verify text, the URL, or a field value, and record passing checks as expect() lines in export_test.
---

# Assertions

`verify` checks the page and answers `PASS:` or `FAIL:` without a screenshot. A mismatch is not an error. Each passing check is recorded in the session's action log, so [`export_test`](/reference/recording#export_test) turns it into an `expect()` assertion in the generated Playwright test.

| Tool | Does | Returns |
| --- | --- | --- |
| [`verify`](#verify) | Check the page: text on it, its URL, or a form field's value. Give exactly one of text, url, or value. | text |

## `verify` {#verify}

Check the page: text on it, its URL, or a form field's value. Give exactly one of text, url, or value.

```python
verify(text: str | None = None, url: str | None = None, value: str | None = None, element_id: int | None = None, present: bool = True)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `text` | `str \| None` | `None` | Text that should be visible on the page (or inside element_id) |
| `url` | `str \| None` | `None` | A pattern the current URL should match: a plain substring, a glob with `*` or `?`, or `re:<regex>` |
| `value` | `str \| None` | `None` | The exact value the input, textarea, or select element_id holds |
| `element_id` | `int \| None` | `None` | For text, only look inside this element; for value, the field (number from the latest screenshot) |
| `present` | `bool` | `True` | With text, False checks that the text is NOT there |

Give exactly one of `text`, `url`, or `value`; anything else is an error, as is `value` without `element_id`.

| Check | Passes when | In the exported test |
| --- | --- | --- |
| `text` | An element with that text is visible on the page; with `element_id`, that element's text contains it. `present=False` inverts either check. | `expect(page.get_by_text("...").filter(visible=True).first).to_be_visible()`, or `to_contain_text` / `not_to_contain_text` on the element's locator |
| `url` | The current URL matches the pattern: `re:` for a regular expression, `*` or `?` for a glob, anything else a substring. | `expect(page).to_have_url(...)` |
| `value` | The input, textarea, or select `element_id` holds exactly that value. | `expect(locator).to_have_value(...)`. Values of password fields are never recorded, so their check becomes a comment. |

```text
→ verify(text="Order confirmed")
PASS: 'Order confirmed' is visible on the page
→ verify(url="/checkout/done")
→ verify(value="ada@example.com", element_id=4)
```

## See also

- [Recording](/reference/recording): `export_test` turns the action log into a test.
