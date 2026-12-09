"""Record the README demo on a real site with BrowserControl's own tools.

Calls the registered MCP tools directly (as the tests do): recording(action="start"), then
the journey below, then recording(action="stop"). Saves, in assets/demo/frames/:
  - trace.zip       the Playwright trace from recording(action="stop") (its screencast is the video)
  - N.png           the annotated Set of Marks screenshot each tool call returned
  - steps.json      each call, its result line, the target box, and wall-clock times

Element IDs on a live site change between runs, so each step names its target by label
and the script looks the ID up in the element map BrowserControl just returned.

Run from the repo root: uv run python assets/demo/record.py
"""

import asyncio
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FRAMES = HERE / "frames"
SCRATCH = Path(tempfile.mkdtemp(prefix="bc-demo-"))

os.environ.update(
    BROWSER_HEADLESS="true",
    BROWSER_IMAGE_FORMAT="png",
    BROWSER_IMAGE_MAX_WIDTH="0",
    BROWSER_VIEWPORT_WIDTH="1280",
    BROWSER_VIEWPORT_HEIGHT="800",
    BROWSER_USER_DATA_DIR=str(SCRATCH / "profile"),
    BROWSER_RECORDINGS_DIR=str(SCRATCH / "recordings"),
    LOG_LEVEL="ERROR",
)

from browsercontrol.browser import browser  # noqa: E402
from browsercontrol.server import mcp  # noqa: E402

# (tool, label of the target element or None, extra args, shown in the transcript)
JOURNEY: list[tuple[str, str | None, dict[str, Any], bool]] = [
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
    ("wait_for", None, {"text": "Please select a journey", "timeout_seconds": 30}, False),
]


def find_id(label: str) -> int:
    """The ID of the element whose text starts with ``label`` (``label#n`` picks the nth).

    ``>label`` is the rightmost element on the same row as ``label`` (an unlabelled + button).
    """
    elem_map = browser.get_element_map()
    if label.startswith(">"):
        row = elem_map[find_id(label[1:])]
        mid = row["y"] + row["height"] / 2
        same_row = [i for i, e in elem_map.items() if e["y"] <= mid <= e["y"] + e["height"]]
        return max(same_row, key=lambda i: elem_map[i]["x"])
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


async def main() -> None:
    shutil.rmtree(FRAMES, ignore_errors=True)
    FRAMES.mkdir()
    steps: list[dict[str, Any]] = []
    try:
        await (await mcp.get_tool("recording")).fn(action="start", name="demo")
        for n, (name, label, extra, shown) in enumerate(JOURNEY):
            args = dict(extra)
            target = None
            if label:
                args["element_id"] = eid = find_id(label)
                e = browser.get_element_map()[eid]
                target = {"x": e["x"], "y": e["y"], "w": e["width"], "h": e["height"]}
            tool = await mcp.get_tool(name)
            start = time.time() * 1000
            result = await tool.fn(**args)
            end = time.time() * 1000
            text, image = result if isinstance(result, tuple) else (result, None)
            first = str(text).splitlines()[0]
            if image is not None and image.data:
                (FRAMES / f"{n}.png").write_bytes(image.data)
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
                    "image": f"{n}.png" if (FRAMES / f"{n}.png").exists() else None,
                    "start": start,
                    "end": end,
                }
            )
            print(f"{n}: {name}({args}) -> {first[:80]} [{marks} marks]")
        saved = await (await mcp.get_tool("recording")).fn(action="stop")
        print(saved.splitlines()[0])
        shutil.copy(SCRATCH / "recordings" / "demo.zip", FRAMES / "trace.zip")
        (FRAMES / "steps.json").write_text(json.dumps(steps, indent=2), encoding="utf-8")
    finally:
        await browser.stop()
        shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
