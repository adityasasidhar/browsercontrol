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
from browsercontrol.tools._compact_schema import CompactSchemas
from browsercontrol.tools._firefox_mode import FirefoxModeMiddleware
from browsercontrol.tools._on_demand import add_note, load_on_demand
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

# Each line of the tool overview in the instructions, by label, and the toolset it documents.
SECTION_TOOLSETS = {
    "Navigation": "navigation",
    "Interaction": "interaction",
    "Waiting, dialogs, downloads": "waiting",
    "Assertions": "assertions",
    "Forms": "forms",
    "Page content": "content",
    "Extraction": "extraction",
    "Tabs": "tabs",
    "Sessions": "sessions",
    "Developer tools": "devtools",
    "Network control": "network",
    "Emulation": "emulation",
    "Recording": "recording",
}

_TOOL_CALL = re.compile(r"\b(\w+)\(")


def overview(text: str) -> dict[str, list[str]]:
    """The tools named on each ``- Label: tool, tool`` line of the instructions, by toolset."""
    tools = {}
    for line in text.split("\n"):
        label, _, names = line.removeprefix("- ").partition(": ")
        if line.startswith("- ") and label in SECTION_TOOLSETS:
            tools[SECTION_TOOLSETS[label]] = names.split(", ")
    return tools


def _bullets(text: str) -> list[str]:
    """Split text into its lines, keeping each bullet's indented continuation with it."""
    items: list[str] = []
    for line in text.split("\n"):
        if items and line.startswith(" ") and items[-1].startswith("- "):
            items[-1] += "\n" + line
        else:
            items.append(line)
    return items


def filter_instructions(text: str, toolsets: Iterable[str]) -> str:
    """Keep only the instructions for the enabled toolsets.

    Drops the overview lines of disabled toolsets, then any other bullet (with its
    continuation lines) that names one of their tools, such as find(), act() or
    set_response_mode(), so the agent is never told about tools it cannot call.
    """
    enabled = set(toolsets)
    missing = {t for name, tools in overview(text).items() if name not in enabled for t in tools}
    return "\n".join(
        item
        for item in _bullets(text)
        if SECTION_TOOLSETS.get(item.removeprefix("- ").partition(": ")[0], "") in enabled | {""}
        and not any(m.group(1) in missing for m in _TOOL_CALL.finditer(item))
    )


INSTRUCTIONS = """Browser automation. Screenshots number the interactive elements in view; tools take that
number as element_id.

- An element keeps its number while it stays on the page. Numbering restarts on a new page, and
  a number whose element left the page or the view is refused.
- Results also quote visible text that is new and not in the element list. "Notice:" lines report
  dialogs and downloads, which are handled automatically.
- find() searches the whole page and scrolls to the match.
- act() runs several steps in one call.
- set_response_mode() drops screenshots from results to save tokens.

Tools:
- Navigation: navigate, scroll, find
- Interaction: click, type_text, press_key, hover, drag, act
- Waiting, dialogs, downloads: wait_for, handle_dialog, list_downloads
- Assertions: verify
- Forms: select_option, check_checkbox, upload_file
- Page content: get_page_content, run_javascript, screenshot, set_response_mode, save_pdf
- Extraction: extract
- Tabs: tabs
- Sessions: session, connect
- Developer tools: get_console_logs, get_network_requests, inspect_element, get_page_performance, cookies, storage
- Network control: mock_route, get_request_details, wait_for_response, export_har
- Emulation: list_devices, emulate
- Recording: recording, export_test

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
mcp.add_transform(CompactSchemas())
# BROWSER_TOOL_LOADING=on-demand: list the everyday tools, and offer the others through search.
if config.tool_loading == "on-demand" and load_on_demand(
    mcp, (t for tools in overview(mcp.instructions).values() for t in tools)
):
    mcp.instructions = add_note(mcp.instructions)

logger.info(f"Browser Control MCP server initialized with toolsets: {sorted(config.toolsets)}")
