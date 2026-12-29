---
title: Tool reference
description: Search and filter the BrowserControl MCP tools, with signatures, parameters, and links to each category's reference.
---

# Tool reference

BrowserControl exposes MCP tools grouped by family. Related operations share one tool, chosen by its arguments: `tabs(action="new")`, `click(id, count=2)`, `emulate(device="iPhone 13")`. Search them below, filter by category, and open any tool for its signature and parameters. Tools marked **screenshot** return a fresh annotated screenshot with their result; tools marked **text** return text only. Either kind can change browser state: `cookies(action="clear")`, for example, returns text. A few tools, such as `tabs`, return a screenshot for some actions and text for others.

<ToolExplorer />

## By category

<CardGrid>
  <Card title="Navigation" link="/reference/navigation">Open URLs, history, scrolling, and <code>find</code>.</Card>
  <Card title="Interaction" link="/reference/interaction">Click, type, keys, hover, drag, and <code>act</code>.</Card>
  <Card title="Waiting & dialogs" link="/reference/waiting">Wait for conditions; dialogs and downloads.</Card>
  <Card title="Assertions" link="/reference/assertions">Verify text, URLs, and field values; recorded into <code>export_test</code>.</Card>
  <Card title="Forms" link="/reference/forms">Dropdowns, checkboxes, and file uploads.</Card>
  <Card title="Content" link="/reference/content">Markdown, element text, JavaScript, screenshots.</Card>
  <Card title="Extraction" link="/reference/extraction">Tables, links, and schema fields as JSON.</Card>
  <Card title="Tabs" link="/reference/tabs">Open, switch, list, and close tabs.</Card>
  <Card title="Sessions" link="/reference/sessions">Your own Chrome and isolated sessions.</Card>
  <Card title="DevTools" link="/reference/devtools">Console, errors, requests, cookies, inspection.</Card>
  <Card title="Network" link="/reference/network">Mocks, response waits, request details, HAR.</Card>
  <Card title="Emulation" link="/reference/emulation">Devices, color scheme, timezone, location, throttling.</Card>
  <Card title="Recording" link="/reference/recording">Traces, snapshots, and test export.</Card>
</CardGrid>

## Also in the reference

- [MCP resources](/reference/resources): captured data readable without a tool call.
- [Configuration](/reference/configuration): environment variables and command-line flags.
- [`tools.json`](/tools.json){target="_blank"}: this catalog as JSON, generated from the server.

<llm-only>

## Every tool

| Tool | Category | Summary |
| --- | --- | --- |
| `find(query, role, nth)` | Navigation | Search the whole page, including content scrolled out of view, and scroll to a match. |
| `navigate(url)` | Navigation | Open a URL, or move through history. Returns the annotated screenshot. |
| `scroll(direction, amount, element_id)` | Navigation | Scroll the page, or bring one element into view. |
| `act(steps, stop_on_error)` | Interaction | Run several steps in one call and return one screenshot at the end. |
| `click(element_id, button, count, x, y)` | Interaction | Click an element by the number shown in the screenshot, or click at x,y. |
| `drag(source_id, target_id)` | Interaction | Drag one element and drop it onto another (sortable lists, kanban cards, sliders). |
| `hover(element_id)` | Interaction | Hover over an element by its ID number. |
| `press_key(key)` | Interaction | Press a keyboard key or key combination on the focused element. |
| `type_text(element_id, text)` | Interaction | Type text into a text field by its ID number, replacing what it holds. |
| `handle_dialog(accept, prompt_text)` | Waiting & dialogs | Choose how to answer the next JS dialog (alert, confirm, prompt, beforeunload). |
| `list_downloads()` | Waiting & dialogs | List files downloaded in this session, with where they were saved. |
| `wait_for(text, selector, state, network_idle, timeout_seconds, seconds)` | Waiting & dialogs | Wait until a condition holds, or for a fixed time. |
| `verify(text, url, value, element_id, present)` | Assertions | Check the page: text on it, its URL, or a form field's value. Give exactly one of text, url, or value. |
| `check_checkbox(element_id, check)` | Forms | Check or uncheck a checkbox (or select a radio button) by element ID. |
| `select_option(element_id, option)` | Forms | Select an option from a dropdown by element ID. |
| `upload_file(element_id, file_path)` | Forms | Upload a file to a file input element. |
| `get_page_content(format, element_id, depth)` | Content | Read the page as text. |
| `run_javascript(script)` | Content | Run JavaScript in the page and return its result (objects as JSON). |
| `save_pdf(file_name, landscape, print_background)` | Content | Save the current page as a PDF in the downloads directory (needs headless Chromium). |
| `screenshot(annotate, full_page)` | Content | Take a screenshot of the page. |
| `set_response_mode(mode)` | Content | Choose how much each tool result shows, to save tokens. Applies to this session. |
| `extract(kind, schema, element_id, index, output_format, contains, limit)` | Extraction | Extract structured data from the page: fields by selector, a table, or links. |
| `tabs(action, index, url)` | Tabs | List, open, switch, or close tabs. |
| `connect(browser, cdp_url, disconnect)` | Sessions | Attach to the user's own browser, so the agent works with their logged-in sessions. |
| `session(action, name, device, url, auth_state)` | Sessions | Manage browser sessions: isolated contexts with their own cookies, storage, and tabs. |
| `cookies(action, name, value, domain, path)` | DevTools | Read or change the session's cookies. |
| `get_console_logs(clear, errors_only)` | DevTools | Get the browser console logs (errors, warnings, info, log) and uncaught page errors. |
| `get_network_requests(num_requests, clear)` | DevTools | Get captured network requests (API calls, resources, etc.). |
| `get_page_performance()` | DevTools | Get page performance metrics (load time, Core Web Vitals). |
| `inspect_element(element_id)` | DevTools | Inspect an element to get its computed styles, dimensions, and properties. |
| `storage(action, kind, key, value)` | DevTools | Read or change localStorage or sessionStorage for the current page's origin. |
| `export_har(name, include_bodies)` | Network | Save the captured network traffic (last 100 requests) as a HAR file. |
| `get_request_details(request_id, include_body)` | Network | Show one captured request in full: headers, POST data, response headers and body. |
| `mock_route(url_pattern, status, body, content_type, headers, abort, remove)` | Network | Answer matching requests with a canned response, or block them, in every tab. |
| `wait_for_response(url_pattern, status, timeout_seconds)` | Network | Wait for a network response whose URL matches, e.g. the API call a click triggered. |
| `emulate(device, width, height, color_scheme, timezone, latitude, longitude, accuracy, network, reset)` | Emulation | Emulate a device, screen size, color scheme, timezone, location, or slow network. |
| `list_devices(contains)` | Emulation | List device names accepted by emulate(device=...) and session(action="create"). |
| `export_test(name, language, clear)` | Recording | Turn the actions taken so far into a replayable Playwright test file. |
| `recording(action, name)` | Recording | Record the session as a Playwright trace, or save snapshots. |

</llm-only>
