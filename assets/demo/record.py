"""Record the demos on real sites with BrowserControl's own tools.

Calls the registered MCP tools directly (as the tests do), one journey from JOURNEYS per run,
and saves in assets/demo/frames/<journey>/:
  - sc/*.png        the browser's own screencast (what the page looked like between calls)
  - N.png           the annotated Set of Marks screenshot each tool call returned
  - steps.json      each call, its result, the target box, and wall-clock times

Element IDs on a live site change between runs, so each step names its target by label
and the script looks the ID up in the element map BrowserControl just returned.

Run from the repo root, one process per journey (they can run at the same time):
    uv run python assets/demo/record.py train
"""

import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SCRATCH = Path(tempfile.mkdtemp(prefix="bc-demo-"))

os.environ.update(
    BROWSER_HEADLESS="true",
    BROWSER_IMAGE_FORMAT="png",
    BROWSER_IMAGE_MAX_WIDTH="0",
    BROWSER_VIEWPORT_WIDTH="1280",
    BROWSER_VIEWPORT_HEIGHT="800",
    BROWSER_USER_DATA_DIR=str(SCRATCH / "profile"),
    LOG_LEVEL="ERROR",
)

from browsercontrol.browser import browser  # noqa: E402
from browsercontrol.server import mcp  # noqa: E402

# (tool, label of the target element or None, extra args, shown in the transcript)
Step = tuple[str, str | None, dict[str, Any], bool]

JOURNEYS: dict[str, list[Step]] = {
    "train": [
        ("navigate", None, {"url": "https://www.nationalrail.co.uk"}, True),
        ("wait_for", None, {"text": "Reject All", "timeout_seconds": 15}, False),
        ("click", "Reject All", {}, True),
        ("click", "Plan Your Journey", {}, True),
        ("wait_for", None, {"selector": "input", "timeout_seconds": 10}, False),
        ("type_text", "Departing from@input", {"text": "Kings Cross"}, True),
        ("wait_for", None, {"text": "London Kings Cross (KGX)"}, False),
        ("click", "London Kings Cross (KGX)@li", {}, True),
        ("type_text", "Going to@input", {"text": "Edinburgh"}, True),
        ("wait_for", None, {"text": "Edinburgh (EDB)"}, False),
        ("click", "Edinburgh (EDB)@li", {}, True),
        ("check_checkbox", "Booking.com@input", {"check": False}, True),
        ("click", "Get times and prices", {}, True),
        ("wait_for", None, {"text": "Please select a journey", "timeout_seconds": 15}, False),
    ],
    "trip": [
        ("navigate", None, {"url": "https://www.ns.nl/en"}, True),
        ("click", "Reject@button", {}, True),
        ("type_text", "Where does your trip start?@input", {"text": "Amsterdam Centraal"}, True),
        ("wait_for", None, {"text": "Railway station"}, False),
        ("click", "Amsterdam Centraal Railway@div", {}, True),
        ("type_text", "Where to?@input", {"text": "Maastricht"}, True),
        ("wait_for", None, {"selector": "[id*='-option-']:has-text('Maastricht')"}, False),
        ("click", "Maastricht Railway@div", {}, True),
        ("click", ".nes-button--primary", {}, True),
        ("wait_for", None, {"network_idle": True}, False),
    ],
    "route": [
        ("navigate", None, {"url": "https://www.openstreetmap.org/directions"}, True),
        ("click", "Foot@label", {}, True),
        ("type_text", "From@input", {"text": "Eiffel Tower, Paris"}, True),
        ("type_text", "To@input", {"text": "Louvre Museum, Paris"}, True),
        ("press_key", None, {"key": "Enter"}, True),
        ("wait_for", None, {"text": "Distance", "timeout_seconds": 20}, False),
        ("wait_for", None, {"network_idle": True}, False),
    ],
    "sketch": [
        ("navigate", None, {"url": "https://excalidraw.com"}, True),
        ("click", "Rectangle", {}, True),
        ("drag", None, {"x": 300, "y": 320, "to_x": 540, "to_y": 460}, True),
        ("press_key", None, {"key": "Enter"}, True),
        ("type_text", "@textarea", {"text": "Agent"}, True),
        ("press_key", None, {"key": "Escape"}, False),
        ("click", "Ellipse", {}, True),
        ("drag", None, {"x": 760, "y": 310, "to_x": 1010, "to_y": 470}, True),
        ("press_key", None, {"key": "Enter"}, True),
        ("type_text", "@textarea", {"text": "Browser"}, True),
        ("press_key", None, {"key": "Escape"}, False),
        ("click", "Arrow", {}, True),
        ("drag", None, {"x": 556, "y": 390, "to_x": 744, "to_y": 390}, True),
    ],
    "data": [
        ("navigate", None, {"url": "https://en.wikipedia.org"}, True),
        ("type_text", "Search Wikipedia@input", {"text": "List of tallest buildings"}, True),
        ("press_key", None, {"key": "Enter"}, True),
        ("find", None, {"query": "Burj Khalifa", "nth": 4}, True),
        (
            "extract",
            None,
            {
                "schema": {
                    "towers": [
                        {
                            "_selector": "table.sticky-header-multi tbody tr:has(td)",
                            "name": "td:nth-of-type(2)",
                            "metres": "td:nth-of-type(3)",
                            "city": "td:nth-of-type(7)",
                        }
                    ]
                }
            },
            True,
        ),
    ],
    "phone": [
        ("navigate", None, {"url": "https://vuejs.org"}, True),
        ("emulate", None, {"device": "iPhone 15"}, True),
        ("click", "Mobile navigation@button", {}, True),
        ("emulate", None, {"color_scheme": "dark"}, True),
    ],
}


def find_id(label: str) -> int:
    """The ID of the element whose text starts with ``label`` (``label#n`` picks the nth).

    ``label@tag`` also matches the tag, and ``.name`` finds a CSS class instead of a label.
    ``>label`` is the rightmost element on the same row as ``label`` (an unlabelled + button).
    """
    elem_map = browser.get_element_map()
    if label.startswith(">"):
        row = elem_map[find_id(label[1:])]
        mid = row["y"] + row["height"] / 2
        same_row = [i for i, e in elem_map.items() if e["y"] <= mid <= e["y"] + e["height"]]
        return max(same_row, key=lambda i: elem_map[i]["x"])
    if label.startswith("."):
        return next(
            i for i, e in elem_map.items() if label[1:] in (e.get("className") or "").split()
        )
    label, _, nth = label.partition("#")
    text, _, tag = label.partition("@")
    hits = [
        i
        for i, e in sorted(elem_map.items(), key=lambda kv: (kv[1]["y"], kv[1]["x"]))
        if " ".join((e.get("text") or "").split()).startswith(text)
        and e.get("tag") != "ul"
        and (not tag or e.get("tag") == tag)
    ]
    if not hits:
        raise RuntimeError(f"no element labelled {text!r}")
    # Prefer the innermost match (smallest box): a <li> over the <div> around it.
    if not nth:
        return min(hits, key=lambda i: elem_map[i]["width"] * elem_map[i]["height"])
    return hits[int(nth)]


class Screencast:
    """Chromium's screencast of the page, at full size (a Playwright trace caps it at 800px)."""

    def __init__(self, out: Path) -> None:
        self.out = out
        self.frames: list[tuple[float, str]] = []
        self.acks: list[asyncio.Future[Any]] = []

    async def start(self) -> None:
        self.out.mkdir()
        self.cdp = await browser.page.context.new_cdp_session(browser.page)
        self.cdp.on("Page.screencastFrame", self._on_frame)
        await self.cdp.send(
            "Page.startScreencast",
            {"format": "png", "maxWidth": 1280, "maxHeight": 1280},
        )

    def _on_frame(self, event: dict[str, Any]) -> None:
        name = f"{len(self.frames):05}.png"
        (self.out / name).write_bytes(base64.b64decode(event["data"]))
        self.frames.append((event["metadata"]["timestamp"] * 1000, f"{self.out.name}/{name}"))
        ack = self.cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
        self.acks.append(asyncio.ensure_future(ack))


# Where the mouse really was during a drag, so the drawn cursor stays on the line.
WATCH_POINTER_JS = """() => {
    window.__bcPointer = [];
    addEventListener('pointermove', e => __bcPointer.push([Date.now(), e.clientX, e.clientY]), true);
}"""


async def main(journey: str) -> None:
    out = HERE / "frames" / journey
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    steps: list[dict[str, Any]] = []
    cast = Screencast(out / "sc")
    try:
        await browser.ensure_started()
        await cast.start()
        for n, (name, label, extra, shown) in enumerate(JOURNEYS[journey]):
            args = dict(extra)
            target = None
            if label:
                args["element_id"] = eid = find_id(label)
                e = browser.get_element_map()[eid]
                target = {"x": e["x"], "y": e["y"], "w": e["width"], "h": e["height"]}
            elif name == "drag":
                target = {"x": args["x"], "y": args["y"], "w": 0, "h": 0}
                await browser.page.evaluate(WATCH_POINTER_JS)
            viewport = browser.page.viewport_size
            tool = await mcp.get_tool(name)
            start = time.time() * 1000
            result = await tool.fn(**args)
            end = time.time() * 1000
            text, image = result if isinstance(result, tuple) else (result, None)
            first = str(text).splitlines()[0]
            if first.startswith("Timed out"):
                raise RuntimeError(f"step {n}: {first}")
            if image is not None and image.data:
                (out / f"{n}.png").write_bytes(image.data)
            marks = len(browser.get_element_map())
            steps.append(
                {
                    "tool": name,
                    "args": args,
                    "shown": shown,
                    "result": first,
                    "text": str(text),
                    "url": browser.page.url,
                    "marks": marks,
                    "target": target,
                    "path": await browser.page.evaluate("window.__bcPointer")
                    if name == "drag"
                    else None,
                    "viewport": viewport,
                    "image": f"{n}.png" if (out / f"{n}.png").exists() else None,
                    "start": start,
                    "end": end,
                }
            )
            print(f"{n}: {name}({args}) -> {first[:80]} [{marks} marks]")
        await asyncio.sleep(0.5)  # the last screencast frames
        saved = {"steps": steps, "frames": sorted(cast.frames)}
        (out / "steps.json").write_text(json.dumps(saved, indent=2), encoding="utf-8")
        print(f"{journey}: {len(cast.frames)} screencast frames")
    finally:
        await browser.stop()
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in JOURNEYS:
        sys.exit(f"usage: record.py {{{'|'.join(JOURNEYS)}}}")
    asyncio.run(main(sys.argv[1]))
