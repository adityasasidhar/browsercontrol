import logging
import re
from collections.abc import AsyncGenerator, Callable, Iterable
from contextlib import asynccontextmanager

from fastmcp import FastMCP

from browsercontrol.browser import browser
from browsercontrol.config import config
from browsercontrol.resources import SessionBindingMiddleware, register_resources
from browsercontrol.tools import (
    register_assertion_tools,
    register_batch_tools,
    register_content_tools,
    register_devtools,
    register_emulation_tools,
    register_extract_tools,
    register_form_tools,
    register_interaction_tools,
    register_navigation_tools,
    register_network_tools,
    register_recording_tools,
    register_search_tools,
    register_session_tools,
    register_tab_tools,
    register_waiting_tools,
)
from browsercontrol.tools._firefox_mode import FirefoxModeMiddleware
from browsercontrol.tools._summary import ImageOmissionMiddleware

# Configure logging
logging.basicConfig(
    level=getattr(logging, config.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastMCP) -> AsyncGenerator[None, None]:
    """Stop the browser when the server stops.

    The browser is not started here: the server must answer the MCP handshake within
    the client's connect timeout (30 s in Claude Code), and a launch can mean
    downloading a browser. Each tool starts it on first use (``ensure_started``).
    """
    logger.info("Starting Browser Control MCP server; the browser starts on the first tool call")
    try:
        yield
    finally:
        logger.info("Shutting down Browser Control MCP server")
        await browser.stop()


# BROWSER_TOOLSETS names -> the register functions that make up each toolset.
TOOLSET_REGISTRARS: dict[str, tuple[Callable[[FastMCP], None], ...]] = {
    "navigation": (register_navigation_tools, register_search_tools),
    "interaction": (register_interaction_tools, register_batch_tools),
    "waiting": (register_waiting_tools,),
    "assertions": (register_assertion_tools,),
    "forms": (register_form_tools,),
    "content": (register_content_tools,),
    "extraction": (register_extract_tools,),
    "devtools": (register_devtools,),
    "network": (register_network_tools,),
    "emulation": (register_emulation_tools,),
    "recording": (register_recording_tools,),
    "tabs": (register_tab_tools,),
    "sessions": (register_session_tools,),
}

# Each tool section of the instructions, by heading, and the toolset it documents.
SECTION_TOOLSETS = {
    "Navigation:": "navigation",
    "Interaction:": "interaction",
    "Waiting, Dialogs and Downloads:": "waiting",
    "Assertions (passing checks become expect() lines in export_test):": "assertions",
    "Forms:": "forms",
    "Page Content:": "content",
    "Extraction:": "extraction",
    "Tab Management:": "tabs",
    "Sessions:": "sessions",
    "Developer Tools:": "devtools",
    "Network Control:": "network",
    "Emulation:": "emulation",
    "Session Recording:": "recording",
}

_TOOL_LINE = re.compile(r"^- (\w+)\(")


_TOOL_CALL = re.compile(r"\b(\w+)\(")


def _section_tools(blocks: Iterable[str]) -> set[str]:
    """The tools listed (``- name(...)``) in the tool sections among ``blocks``."""
    return {
        m.group(1)
        for b in blocks
        if b.split("\n", 1)[0] in SECTION_TOOLSETS
        for line in b.split("\n")
        if (m := _TOOL_LINE.match(line))
    }


def _bullets(block: str) -> list[str]:
    """Split a block into its lines, keeping each bullet's indented continuation with it."""
    items: list[str] = []
    for line in block.split("\n"):
        if items and line.startswith(" ") and items[-1].startswith("- "):
            items[-1] += "\n" + line
        else:
            items.append(line)
    return items


def filter_instructions(text: str, toolsets: Iterable[str]) -> str:
    """Keep only the instructions for the enabled toolsets.

    Drops the tool sections of disabled toolsets, then any other bullet (with its
    continuation lines) that names one of their tools, such as the feature list's
    find(), act() and set_response_mode(), so the agent is never told about tools
    it cannot call.
    """
    enabled = set(toolsets)
    blocks = text.split("\n\n")
    known = _section_tools(blocks)
    kept_blocks = [
        b for b in blocks if SECTION_TOOLSETS.get(b.split("\n", 1)[0], "") in enabled | {""}
    ]
    missing = known - _section_tools(kept_blocks)
    return "\n\n".join(
        "\n".join(
            item
            for item in _bullets(b)
            if not any(m.group(1) in missing for m in _TOOL_CALL.finditer(item))
        )
        for b in kept_blocks
    )


INSTRUCTIONS = """Full-featured browser automation for AI agents.

Features:
- Set of Marks (SoM): Screenshots show numbered interactive elements.
- find(): Search by text or control label across the whole page and scroll to a match.
- act(): Batch several steps into one call with one screenshot.
- Developer Tools: Console logs, network requests with headers and bodies, errors.
- Network Control: Mock or block requests, wait for responses, export HAR.
- Emulation: Viewport size, geolocation, dark mode, and offline mode. Live device and timezone
  overrides and network speed throttling require Chromium.
- Extraction: Tables, links, and schema-driven JSON.
- Session Recording: Traces, snapshots, and export of the session as a Playwright test.
- Sessions: Persistent logged-in profile, isolated sessions, your own Chrome over CDP
  (Chromium engine), or your own Firefox through the BrowserControl extension.
- JS dialogs and downloads are handled automatically and reported in the next result.
- Response modes: set_response_mode("text" | "diff" | "none") drops screenshots from
  results to save tokens; screenshot() always returns one.

Element IDs are stable: an element keeps its number across clicks, scrolls, and
screenshots for as long as it stays on the page, and new elements get new
numbers. Numbering restarts on a new page. Use the returned IDs after navigation.
Only elements in view are listed; an ID
whose element left the page or the view is refused as stale. Text after "Notice:"
reports dialogs and downloads that happened during the last action.

Navigation:
- navigate(url) - a URL, or "back", "forward", "reload"
- scroll(direction, amount, element_id) - element_id scrolls that element into view
- find(query, role, nth)

Interaction:
- click(element_id, button, count, x, y) - button="right" for menus, count=2 to double-click; x, y instead of element_id
- type_text(element_id, text)
- press_key(key)
- hover(element_id)
- drag(source_id, target_id)
- act(steps, stop_on_error)

Waiting, Dialogs and Downloads:
- wait_for(text, selector, state, network_idle, timeout_seconds, seconds) - seconds alone is a plain pause
- handle_dialog(accept, prompt_text)
- list_downloads()

Assertions (passing checks become expect() lines in export_test):
- verify(text, url, value, element_id, present) - exactly one of text, url, value

Forms:
- select_option(element_id, option)
- check_checkbox(element_id, check)
- upload_file(element_id, file_path)

Page Content:
- get_page_content(format, element_id, depth) - format "markdown", "text" (one element), "aria", or "info" (title, URL)
- run_javascript(script)
- screenshot(annotate, full_page)
- set_response_mode(mode)
- save_pdf(file_name, landscape, print_background)

Extraction:
- extract(kind, schema, element_id, index, output_format, contains, limit) - kind "schema", "table", or "links"

Tab Management:
- tabs(action, index, url) - action "list", "new", "switch", or "close"

Sessions:
- session(action, name, device, url, auth_state) - action "list", "create", "switch", "close", "save_auth", or "list_auth"
- connect(browser, cdp_url, disconnect) - browser "chrome" (your Chrome over CDP) or "firefox" (the BrowserControl extension)

Developer Tools:
- get_console_logs(clear, errors_only) - includes uncaught page errors
- get_network_requests(num_requests, clear)
- inspect_element(element_id)
- get_page_performance()
- cookies(action, name, value, domain, path) - action "get", "set", "delete", or "clear"
- storage(action, kind, key, value) - action "get", "set", or "clear"

Network Control:
- mock_route(url_pattern, status, body, content_type, headers, abort, remove) - remove=True takes mocks away
- get_request_details(request_id, include_body)
- wait_for_response(url_pattern, status, timeout_seconds)
- export_har(name, include_bodies)

Emulation:
- list_devices(contains)
- emulate(device, width, height, color_scheme, timezone, latitude, longitude, accuracy, network, reset) - any combination; no options reports what is active

Session Recording:
- recording(action, name) - action "start", "stop", "snapshot", or "list"
- export_test(name, language, clear)

Resources (read without a tool call): browser://console, browser://network,
browser://network/{request_id}, browser://errors, browser://tabs,
browser://downloads, browser://actions, browser://sessions."""

# Create the MCP server; the instructions are filtered once the toolsets are registered.
mcp = FastMCP("BrowserControl", instructions=INSTRUCTIONS, lifespan=lifespan)

# While attached to Firefox, only the Firefox-capable tools run.
mcp.add_middleware(FirefoxModeMiddleware())
# Each tool call and resource read runs in the calling client's session.
mcp.add_middleware(SessionBindingMiddleware())
# Results whose response mode skipped the screenshot leave out the image.
mcp.add_middleware(ImageOmissionMiddleware())

# Register the enabled toolsets (BROWSER_TOOLSETS; every toolset by default).
for toolset, registrars in TOOLSET_REGISTRARS.items():
    if toolset in config.toolsets:
        for register in registrars:
            register(mcp)
register_resources(mcp)

mcp.instructions = filter_instructions(INSTRUCTIONS, config.toolsets)

logger.info(f"Browser Control MCP server initialized with toolsets: {sorted(config.toolsets)}")
