---
title: FAQ
description: Short answers to common questions about BrowserControl's cost, privacy, models, browsers, and limits.
---

# FAQ

## Does BrowserControl call an AI model?

No. It's a tool server: your client's model decides what to do, and BrowserControl does it. It needs no API key and adds no per-action cost.

## Does my browsing leave my machine?

Not because of BrowserControl. The browser, its profile, captured traffic, recordings, and downloads all stay local. What does leave is what your MCP client sends to its model: tool results, including screenshots and page text. Treat pages the agent visits the way you'd treat anything else you paste into a chat.

## Which models work best?

Any model your client supports can use the text element list, but BrowserControl is designed for models that can see images, since each result includes the annotated screenshot.

## Can it use Firefox or Safari?

Firefox, yes, two ways. BrowserControl can launch its own Firefox (set [`BROWSER_ENGINE=firefox`](/reference/configuration#browser_engine)), or work in the Firefox you already use through its extension: see [Use your own Firefox](/recipes/your-firefox). Safari, no. It can [emulate phones and tablets](/recipes/responsive) in Chromium, but not Safari's engine.

## Why does a site ignore the agent's clicks in my Firefox?

Firefox gives extensions no way to send real mouse and keyboard input, so in [your own Firefox](/recipes/your-firefox) BrowserControl simulates it with page events. A page can tell those apart from yours, and a few ignore them on purpose: payment fields, some sign-in forms, rich text editors, and games. When an action changes nothing, the result says so. Do that step yourself in the shared tab, or use BrowserControl's own browser, which sends real input.

## Can it see my everyday Chrome tabs?

Only if you start Chrome with remote debugging and attach with `connect`. Even then it opens its own tab and doesn't touch yours unless asked. By default it uses a separate browser with its own profile. In Firefox, it sees only the tabs you share through its extension.

## Do numbers change after every action?

No. An element keeps its number for as long as it stays on the page, and new elements get new numbers. Numbering restarts on a new page. A number whose element is gone is refused, not applied to something else. See [Set of Marks](/concepts/set-of-marks#stable-ids).

## Can several agents use it at once?

Yes. Run it [over HTTP](/guide/http) and connect each client to the same URL. Add `--isolate-clients`, and give each agent its own token in [`BROWSER_AUTH_TOKENS`](/guide/http#per-client-tokens), so each agent gets its own cookies, tabs, and traffic.

## Can it solve CAPTCHAs or get past bot protection?

No, and it isn't built to. If a site challenges the agent, sign in yourself through [your own Chrome](/recipes/your-chrome), or use a different source.

## Where does it keep files?

Under `~/.browsercontrol/`: the profile, recordings, snapshots, downloads, and generated tests. Each location can be moved; see [Configuration](/reference/configuration#paths).

## How do I see what the agent is doing?

The browser window is visible by default (set `BROWSER_HEADLESS=true` to hide it). You can also record a [trace](/recipes/record-tests) and replay it afterwards.
