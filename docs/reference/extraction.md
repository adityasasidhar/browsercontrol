---
title: Extraction
description: Tables, links, and schema-driven fields as JSON, with no screenshot.
---

# Extraction

Structured data out of the page, as text only: fields picked by CSS selector, a table, or the page's links.

| Tool | Does | Returns |
| --- | --- | --- |
| [`extract`](#extract) | Extract structured data from the page: fields by selector, a table, or links. | text |

## `extract` {#extract}

Extract structured data from the page: fields by selector, a table, or links.

```python
extract(kind: Literal['schema', 'table', 'links'] = 'schema', schema: dict[str, Any] | None = None, element_id: int | None = None, index: int = 1, output_format: Literal['json', 'markdown', 'csv'] = 'json', contains: str = '', limit: int = 100)
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `kind` | `Literal["schema", "table", "links"]` | `"schema"` | "schema" (default), "table", or "links" |
| `schema` | `dict[str, Any] \| None` | `None` | For "schema": the fields to extract, as described above |
| `element_id` | `int \| None` | `None` | For "table": an element inside (or containing) the table |
| `index` | `int` | `1` | For "table": which table on the page, 1-based, when element_id is omitted |
| `output_format` | `Literal["json", "markdown", "csv"]` | `"json"` | For "table": "json" (rows keyed by header), "markdown", or "csv" |
| `contains` | `str` | `""` | For "links": only links whose text or URL contains this (case-insensitive) |
| `limit` | `int` | `100` | For "links": maximum number of links to return (default 100) |

`kind` picks what to extract. Every kind returns text only.

### Fields by selector (`kind="schema"`)

The default. Each value in `schema` is a CSS selector, optionally with `@attr`:

| Value | Returns |
| --- | --- |
| `"h1"` | Text of the first match (a form field gives its value) |
| `"a@href"` | An attribute of the first match; `href` and `src` come back absolute |
| `"@href"` | An attribute of the scoped element itself |
| `[".tag"]` | Text of every match |
| `[{"_selector": ".card", …}]` | One object per match, fields relative to it |
| `{"_selector": "#main", …}` | One object scoped to the first match |

```text
→ extract(schema={"title": "h1",
                  "products": [{"_selector": ".product", "name": "h3",
                                "price": ".price", "url": "a@href"}]})
```

Selectors run against the main document, not inside iframes or shadow roots.

### A table (`kind="table"`)

Works on HTML `<table>` (honoring `<thead>`, an all-`<th>` first row, and `colspan`) and on ARIA `role="table"` and `role="grid"` widgets. Point at a table with any element inside it (`element_id`), or pick one by `index` (1-based). `output_format` is `json` (rows keyed by header), `markdown`, or `csv`.

```text
→ extract(kind="table")
table #1: 2 row(s), 2 header(s)
[{"Name": "Apple", "Price": "1"}, {"Name": "Pear", "Price": "2"}]
→ extract(kind="table", element_id=17, output_format="markdown")
```

### Links (`kind="links"`)

Every link, shadow DOM included, as `{text, href, visible}`, with absolute URLs and duplicates removed. `contains` filters by text or URL (case-insensitive), and `limit` caps how many come back.

```text
→ extract(kind="links", contains="docs")
```

## See also

- [Extract data](/recipes/extract-data)
