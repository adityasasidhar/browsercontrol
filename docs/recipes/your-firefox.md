---
title: Use your own Firefox
description: Share a tab of the Firefox you already use with the agent through the BrowserControl extension, signed-in sites included.
---

# Use your own Firefox

Let the agent work in the Firefox you already use, in the sites you're signed in to, by sharing one tab with it. You choose which tabs it can see. It can't reach any other tab.

> Connect to my Firefox and find the tracking number of my last order on shop.example.com.

::: tip Works with either engine
Attaching to Firefox works whatever `BROWSER_ENGINE` is set to. While attached, BrowserControl's own browser is closed. Disconnecting brings it back on the next tool call.
:::

```text
→ connect(browser="firefox")      # the first time: "Pairing code: 123-456"
→ connect(browser="firefox")      # after you share a tab: a screenshot of it
→ navigate("https://shop.example.com/orders")
→ find("Order #", role="link")
→ click(14)
→ wait_for(text="Tracking number")
→ get_page_content()
→ connect(disconnect=True)
```

<div class="steps">

### Install the extension

The extension is coming to addons.mozilla.org. Until it's listed there, load it from a copy of the BrowserControl repository. It needs Firefox 140 or later.

1. Get the repository: `git clone https://github.com/adityasasidhar/browsercontrol`.
2. In Firefox, open `about:debugging#/runtime/this-firefox` and choose **Load Temporary Add-on…**.
3. Pick `extension/firefox/addon/manifest.json` in the clone.

Firefox removes a temporary add-on, and what it stored, when Firefox restarts. After a restart, load it again and pair again with the new code the agent shows.

If the extension's popup shows **Allow access to websites**, allow it: the extension reads only the tabs you share.

::: details Developing BrowserControl?
`npx web-ext run --source-dir extension/firefox/addon` starts a fresh Firefox profile with the extension loaded, and reloads it when you change its files.
:::

### Pair once

Ask the agent to connect to Firefox. The first time, it replies with a code:

```text
Pairing code: 123-456 (valid 2 minutes). In Firefox, click the BrowserControl button,
enter the code, then choose Share this tab on the tab the agent should use.
```

Click the BrowserControl button in Firefox's toolbar, type the code under **Enter the pairing code shown by your agent**, and choose **Pair**. Firefox remembers the pairing, so later connections need no code. If a code expires or doesn't work, ask the agent to connect again for a new one.

### Share a tab

On the tab the agent should use, click the toolbar button and choose **Share this tab with BrowserControl**. Shared tabs show a red **BC** badge on the button.

A tab opened from a shared tab, by a link that opens a new tab, is shared too, and the agent is told about it. The agent can't open, see, or act on any other tab.

### Work as usual

These tools work in Firefox, with numbered screenshots as usual:

`navigate`, `scroll`, `find`, `click`, `type_text`, `press_key`, `select_option`, `check_checkbox`, `get_page_content`, `screenshot`, `tabs`, `wait_for`, `act`, `set_response_mode`, and `connect`.

Any other tool returns an error that lists these. `screenshot(full_page=True)` and `get_page_content(format="aria")` aren't available in Firefox, and an `act` step that hovers or drags fails with a message saying so; the other steps still run, as `stop_on_error` decides.

`wait_for` checks the page from inside Firefox, so a wait is a single request however long it takes. It looks for text and selectors in every frame and open shadow root of the tab. `network_idle` waits until the shared tab has had no request in flight for half a second.

### Stop sharing or detach

In the popup, **Stop sharing** takes one tab back; once no tab is shared, the agent can't open new tabs either. **Disconnect** stops sharing every tab and closes the connection. From the agent's side:

```text
→ connect(disconnect=True)
```

This only detaches: Firefox and its tabs stay open, and BrowserControl goes back to its own browser.

</div>

## What doesn't work, and why

Firefox gives extensions no way to send real mouse and keyboard input, the way Chrome's debugging protocol does. BrowserControl simulates the input with page events instead, so:

- **Some sites ignore the simulated input.** A page can tell these events from your own (`isTrusted` is false). Most sites accept them. Payment fields, some sign-in forms, rich text editors, and games may not. When a click or key press changes nothing visible, the result says so. Do those steps yourself in the shared tab.
- **Only some keys run the browser's own action.** `press_key` runs it for Enter, Tab, Shift+Tab, Backspace, Delete, and Ctrl+A (Cmd+A on a Mac). Other keys reach the page's own key handlers only: an arrow key doesn't move the cursor, and Ctrl+T doesn't open a tab.
- **Pages can't open windows from script.** Links that open a new tab work, because the extension opens them itself. A tab a page opens with `window.open()` after a click is stopped by Firefox's popup blocker.
- **Firefox keeps extensions out of some pages:** `about:` pages, addons.mozilla.org and other Mozilla sites, the built-in PDF viewer, reader view, and `view-source:`. The tools say "BrowserControl can't see this page in Firefox" there.
- **Dialogs block the tab.** While an `alert`, `confirm`, or `prompt` is open, the page can't run anything. The tool waits [`BROWSER_TIMEOUT`](/reference/configuration#browser_timeout), then asks you to answer the dialog.
- **The DevTools features need BrowserControl's own browser:** console and network capture, emulation, recordings, test export, isolated sessions, and running JavaScript.

## Port

The extension connects to BrowserControl on this computer, at `127.0.0.1` port 9233. If another program uses that port, set [`BROWSER_FIREFOX_PORT`](/reference/configuration#browser_firefox_port) for the server. Set the same number under **Settings → Port** in the popup.

::: danger Sharing a tab is full control of that tab
While a tab is shared, the agent can read everything on it and act as you on that site, including in accounts you're signed in to. Share only the tabs the task needs, and stop sharing when it's done. The extension talks only to BrowserControl on this computer, and only after you pair it.
:::
