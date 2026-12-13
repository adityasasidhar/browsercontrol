# addons.mozilla.org listing

The text to paste into the add-on's listing on addons.mozilla.org (AMO) when submitting a
version. Keep it in step with `addon/manifest.json` and `docs/recipes/your-firefox.md`.

- **Name:** BrowserControl
- **Add-on ID:** `browsercontrol@adityasasidhar.github.io` (it can never change after the first
  submission)
- **Slug:** `browsercontrol` (the docs link to `https://addons.mozilla.org/firefox/addon/browsercontrol/`)
- **Category:** Other
- **Licence:** MIT
- **Homepage:** https://adityasasidhar.github.io/browsercontrol/recipes/your-firefox
- **Support site:** https://github.com/adityasasidhar/browsercontrol/issues

## Summary

At most 250 characters.

> Let your AI agent work in the Firefox tabs you share with it. BrowserControl shows the agent
> numbered screenshots of the tab and lets it click, type, and navigate there, through the
> BrowserControl app on your computer.

## Description

> BrowserControl connects an AI agent (Claude Code, Cursor, and other MCP clients) to the tabs
> you choose in your everyday Firefox, so it can work in sites you're already signed in to.
>
> **How it works**
>
> 1. Run the BrowserControl server (`uvx browsercontrol`) in your agent's MCP settings.
> 2. Ask the agent to connect to Firefox. It shows a pairing code.
> 3. Click the BrowserControl button, enter the code, and choose **Share this tab with
>    BrowserControl** on the tab the agent should use.
>
> The agent then sees the tab as a screenshot with numbered boxes on everything it can click,
> and acts by number: navigate, scroll, find, click, type, press keys, pick from dropdowns, tick
> checkboxes, wait for the page, and read the page. Tabs opened from a shared tab are shared too.
>
> **You stay in control**
>
> - The agent can only use tabs you share, marked with a red BC badge. Choose **Stop sharing**
>   or **Disconnect** at any time.
> - The extension talks only to the BrowserControl server on your own computer (127.0.0.1), and
>   only after you pair it with the code your agent shows.
> - It runs only the code that ships with it; the server can't send it scripts to run.
>
> **Limits**
>
> Firefox gives extensions no way to send real mouse and keyboard input, so BrowserControl
> simulates it with page events. Most sites accept these, but some payment fields, sign-in
> forms, and rich editors ignore them. Firefox also keeps extensions out of about: pages,
> addons.mozilla.org, the PDF viewer, reader view, and view-source.
>
> BrowserControl is open source: https://github.com/adityasasidhar/browsercontrol

## Permissions, and why each is needed

| Permission | Why |
| --- | --- |
| Access your data for all websites (`<all_urls>`) | To take screenshots of, read, and act on whichever tab the user shares, and the frames inside it, on any site. Nothing is read from tabs that aren't shared. |
| `scripting` | To run the extension's own page scripts (finding the clickable elements, clicking, typing) in shared tabs. |
| `tabs` | To capture the shared tab, read its title and URL, open links in new tabs, and switch between and close the agent's tabs. |
| `webNavigation` | To list a tab's frames and to know when a navigation in a shared tab has finished. |
| `webRequest` | To wait until a shared tab's network requests have finished after an action, or when the agent asks to wait for the network to go quiet, so the next screenshot shows the result. Requests are only counted, never read or changed. |
| `storage` | To remember the pairing secret and the port setting. |

## Data collection

Declared in `addon/manifest.json` under `browser_specific_settings.gecko.data_collection_permissions`:

| Category | What and why |
| --- | --- |
| Website content (`websiteContent`) | Screenshots, text, and HTML of the tabs the user shares go to the BrowserControl server on the user's own computer, which passes them to the user's AI agent. The agent's model provider may receive them, under the user's agreement with that provider. |
| Browsing activity (`browsingActivity`) | The URLs and titles of shared tabs go the same way, so the agent knows which page it is on. |

Both are required: the extension can't do its job without them. Nothing is sent anywhere other
than the BrowserControl server at `127.0.0.1`, nothing is collected from tabs the user hasn't
shared, and there is no analytics or telemetry.

## Screenshots

Take these at submission time, from a build of the version being submitted:

1. The popup asking for the pairing code.
2. The popup on a shared tab ("Shared with BrowserControl"), with the BC badge visible.
3. An agent's numbered screenshot of a shared tab.

## Reviewer notes

> The add-on has no build step: the submitted files are the source. `content/page-scripts.js`
> is generated from the Python server's JavaScript by `scripts/gen_extension_scripts.py` in the
> repository and committed; it contains no remote or obfuscated code. To test: run
> `uvx browsercontrol`, call the `connect` tool with `browser="firefox"` from an MCP client (or
> the MCP Inspector), and pair with the code it returns.
