---
title: Set of Marks
description: How BrowserControl numbers what an agent can use, how numbers stay with their elements, and what happens when one goes stale.
---

# Set of Marks

**Set of Marks** is a way of prompting a vision model: draw a numbered box around each thing it can act on, and let it answer with a number. BrowserControl uses it as its whole interface. Each annotated screenshot outlines every usable control, and the same numbers come back as a text list.

![A demo web form with numbered boxes on every field and button](/images/annotated-web-form.webp)

An agent looking at this calls `type_text(3, "Hello")` for the text input and, after reading the new map, `click(2)` for Submit.

The technique comes from the paper [Set-of-Mark Prompting Unleashes Extraordinary Visual Grounding in GPT-4V](https://arxiv.org/abs/2310.11441).

## What gets a number

An element is numbered when it is **interactive**, **in the viewport**, and **not covered**.

**Interactive** means any of:

- links, buttons, inputs (except hidden ones), selects, textareas, `summary`, `label[for]`
- elements with a role such as `button`, `link`, `tab`, `menuitem`, `checkbox`, `radio`, `switch`, `option`, `combobox`, or `textbox`
- `contenteditable` regions, `[onclick]`, and focusable `[tabindex]` elements
- elements that start a `cursor: pointer` area, which catches framework click handlers that leave no attribute behind
- elements a page made clickable from JavaScript (a `click`, `dblclick`, `mousedown`, or `pointerdown` listener, or an `onclick` property). A list, table, or other wrapper that listens for clicks on its children, a part of a button or link, and anything over a quarter of the viewport are left out

Listeners are recorded from the moment a page opens. In a Chrome you attached over CDP that covers only the tabs the agent opens, and in Firefox through the extension it is not available.

**In the viewport** means at least partly on screen. Off-screen controls get no number until you scroll to them or `find` them.

**Not covered** means the element itself is what you would click at that spot. A control under a cookie banner, modal, or sticky header gets no number. There is one exception: checkboxes, radios, and file inputs that a site makes transparent and replaces with a styled stand-in are still numbered, because they still work.

Detection runs in **every frame**, cross-origin iframes included, and descends into **open shadow roots**. The text list uses form labels and ARIA labels to identify fields and icon buttons, and an element with no text is listed by its id or class. **Disabled** controls are numbered too, drawn grey, and listed as `(disabled)`, so the agent can see that a button exists but needs something first.

## Where a number sits {#labels}

Each number is drawn on a red tag that touches its box, normally just above the box's top-left corner. When that spot would run into another number, the tag moves to the next free spot around the same box: inside its top-left corner, above or inside its top-right corner, to its left, or below it. On a very crowded page a tag can still touch another, but it is never left out.

A box that covers more than a quarter of the screenshot, such as a scrollable content area, is outlined without the red tint, so the page inside it stays readable.

## A number stays with its element {#stable-ids}

Every action ends with a fresh map, but numbers are **stable**: an element keeps its number for as long as it stays on the page. If 7 is the Save button, it is still 7 after you type into a field, open a menu, scroll away and back, or take another screenshot. Elements that appear get the next unused number; a number is never handed to a different element on the same page.

How an element is recognized:

1. **Same node.** The first time BrowserControl sees an element it tags the node. If that node is still there and shows the same content, it keeps its number.
2. **Same element, new node.** Frameworks often re-render a list by replacing its nodes. A new node in the same document, with the same content and the same place in the DOM, gets the old number.

A node that now shows different content (a recycled row in a virtual list) is a different element and gets a new number.

Numbering restarts at 1 on a **new page**: a navigation or reload, or a single-page app route change after which nothing is recognized. Scrolling never restarts it. If navigation happens during an action or batch, the old numbers are stale until BrowserControl shows the new page.

Only elements in view are listed. A number whose element scrolled out of view or left the page is refused as stale until it comes back. Maps are kept per tab, so an ID from one tab never resolves against another.

## Stale IDs {#stale-ids}

When the agent passes a number, BrowserControl finds that element again by a tag it placed on it during the screenshot, using a locator scoped to the element's own frame. Before acting it checks that the element is still the one the screenshot showed. If the check fails, because the element moved or was re-rendered, it collects the page again and, when the same number still names the same element, acts on it. It refuses only when the element has:

- been removed from the page, or its frame has gone
- become hidden
- changed content (a framework recycled the node for something else)
- been duplicated, so the tag is ambiguous
- scrolled out of view

A refusal returns an error and a fresh screenshot to choose from:

```text
Error: Element 7 is stale (it is no longer on the page, or not in view). The
page changed since the last screenshot; use the IDs in the fresh one below.

Found 18 interactive elements:
  ...
```

A number this tab never handed out gets `Error: Element 42 not found. Valid IDs: [1, 2, 3, …]`. In both cases nothing was clicked, so it's safe to retry with a number from the new map.

## When the control you want has no number

| Situation | What to do |
| --- | --- |
| It's below the fold and you know its text | `find("Delete account")` searches the whole page, iframes and shadow DOM included, scrolls to it, and returns its number. |
| You're exploring | `scroll("down")` and read the new map. |
| You can see it, but it has no number | Something covers it. Close the banner or modal first. |
| It's a canvas or a map with no elements | `click(x=..., y=...)` with coordinates from the screenshot. |

## Crowded pages

On a page with hundreds of controls, picking from the screenshot gets noisy. Some ways around that:

- **Search instead of scanning.** `find("Add to cart", role="button")` lists every match with its number and skips text that isn't a button.
- **Batch.** Once you have the numbers you need, `act` runs the steps in a single call.
- **Extract instead of reading.** [`extract`](/reference/extraction) returns tables, links, and schema fields as structured data without picking elements at all.
- **Read one element.** `get_page_content(format="text", element_id=id)` returns an element's full, current text.

## Why not selectors?

Selectors are written by the model, so they can be wrong, and they break when a site changes its markup. Accessibility trees are precise on well-built sites, but they're long and give the model no picture of the page. Numbers on a screenshot give the model something it can see and something it can't get wrong by inventing: it can only pick a number that exists. See [How it compares](/concepts/comparison).
