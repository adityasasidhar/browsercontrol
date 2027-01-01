---
title: How it compares
description: How BrowserControl's numbered-screenshot approach differs from accessibility-tree servers, LLM-driven browser frameworks, and pixel-level computer use.
---

# How it compares

There are several good ways to give an agent a browser. They differ mostly in **what the model sees** and **who decides the next step**.

## Four approaches

| Approach | The model sees | The model acts by | Examples |
| --- | --- | --- | --- |
| **Numbered screenshots** | A screenshot with numbered boxes, plus the same list as text | Naming a number: `click(7)` | BrowserControl |
| **Accessibility snapshots** | A text tree of the page's roles and names, with references | Naming a reference from the tree | Playwright MCP |
| **Framework with its own LLM** | Whatever the framework shows its internal model | Natural-language instructions the framework turns into actions | Browser Use, Stagehand |
| **Pixels and coordinates** | A plain screenshot | Clicking at `x, y` | Computer-use style agents |

## Numbered screenshots

**Strengths**

- The model gets a picture *and* precise targets. Layout, color, and state are visible; icon-only buttons and input types are named in the list.
- It can't invent a target, since it can only pick a number that exists. Out-of-date numbers are refused rather than applied to whatever moved in.
- What the model sees is what a user sees: elements covered by a modal or overlay get no number.

**Trade-offs**

- By default each action returns an image, which costs more tokens than a short text snapshot. The text list helps a text-only model, but the approach is designed for vision models.
- Only what's on screen is numbered, so long pages need `find` or scrolling.

## Accessibility snapshots

Servers like [Playwright MCP](https://github.com/microsoft/playwright-mcp) describe the page as a tree of roles and names. On well-built, accessible sites this is precise and compact, and it works with models that can't see images. It reaches iframes and shadow DOM too, and costs far fewer tokens per step than a screenshot. The model gets no picture of layout or visual state.

**Pick it when** token cost matters most, your model is text-only, or the task doesn't depend on how the page looks.

## Frameworks with their own LLM

Libraries such as [Browser Use](https://browser-use.com) and [Stagehand](https://stagehand.dev) put a model inside the automation layer: you describe a goal or step in words, and the framework decides what to click. That's convenient, but every step calls a model behind the scenes, which brings its own API key, latency, and cost.

**Pick it when** you're building an automation in code and want the framework to plan the steps.

## Pixels and coordinates

Computer-use agents click at coordinates on a plain screenshot. It works on anything, including canvases and native apps, but the model must locate targets precisely by itself, which is where most mistakes happen. BrowserControl keeps [`click(x=..., y=...)`](/reference/interaction#click) for the cases where nothing has a number.

## Benchmark

The same agent and model on the same web tasks, with only the browser server changed.

<Benchmarks />

<llm-only>

REAL, 100 tasks, one round:

| | BrowserControl | Playwright MCP | Chrome DevTools MCP |
| --- | --- | --- | --- |
| Tasks passed | 71/100 | 64/100 | 59/100 |
| Steps per task | 21.7 | 28.2 | 29.4 |
| Input tokens per task | 469,829 | 796,346 | 1,085,166 |
| Cost per task at list price | $0.0073 | $0.0101 | $0.0127 |
| Median time per task | 71.6s | 68.0s | 77.3s |
| Mean time per task | 85s | 74s | 73s |

MiniWoB++, 34 tasks, three rounds:

| | BrowserControl | Playwright MCP | Chrome DevTools MCP |
| --- | --- | --- | --- |
| Tasks passed | 100/102 | 97/102 | 93/102 |
| Steps per task | 6.7 | 10.5 | 11.0 |
| Input tokens per task | 69,103 | 90,623 | 153,107 |
| Cost per task at list price | $0.0023 | $0.0024 | $0.0036 |
| Median time per task | 14.4s | 21.0s | 23.2s |

OpenCode with DeepSeek V4.1 Flash, December 2026 to January 2027. REAL covers 100 of its 121 tasks: 10 were offline, and 11 had scoring we couldn't rely on. BrowserControl's lead over Playwright in tasks passed could be chance, and six of the tasks could not be passed by any server. BrowserControl was improved using the MiniWoB++ tasks and ran later than the other two there, and the differences in tasks passed could be chance.

</llm-only>

## Where BrowserControl fits

Choose it when you want:

- **Vision and text together**, with targets the model can't get wrong by guessing.
- **Everything local.** BrowserControl calls no model and needs no API key. The browser, its profile, and its captured traffic stay on your machine.
- **A full toolbox** in one server: debugging, network mocking, emulation, recording, and test export, alongside the clicks.
- **Your real browser**: a persistent logged-in profile, your own Chrome attached over CDP, or tabs you share from your own Firefox.
- **To see the page**: layout and visual bugs, mobile and dark-mode checks, and UIs where the picture matters.
