"""Turn the recording from record.py into assets/demo.webp (the README demo).

Run from the repo root, after record.py:
    uv run python assets/demo/render.py                 # write assets/demo.webp
    uv run python assets/demo/render.py --frame MS      # write one PNG of that moment

The page images are real: the Playwright trace's screencast (from recording(action="start") and
recording(action="stop")) and the annotated screenshots the tools returned. Long waits are fast-forwarded,
and the frame shows the speed-up while they are.
"""

import html
import io
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
FRAMES = HERE / "frames"
OUT = HERE.parent / "demo.webp"
FPS = 10
# Output size: frames are drawn at 860x794 and scaled down, to stay under the repo's 1000 KB cap.
SCALE = 0.85


def screencast() -> list[tuple[float, str]]:
    """Extract the trace's screencast frames; return (wall-clock ms, relative path) pairs."""
    out = FRAMES / "sc"
    out.mkdir(exist_ok=True)
    frames = []
    with zipfile.ZipFile(FRAMES / "trace.zip") as z:
        for line in z.read("trace.trace").decode().splitlines():
            ev = json.loads(line)
            if ev.get("type") != "screencast-frame":
                continue
            name = Path(ev["file"]).name
            target = out / name
            if not target.exists():
                target.write_bytes(z.read(ev["file"]))
            frames.append((ev["frameSwapWallTime"], f"frames/sc/{name}"))
    return sorted(frames)


def call_text(step: dict[str, Any]) -> tuple[str, str]:
    """The call as shown in the transcript: (html, plain)."""
    a = step["args"]
    name = "navigate" if step["tool"] == "navigate_to" else step["tool"]  # older recordings

    def s(v: str) -> str:
        return f'<span class="s">"{html.escape(v)}"</span>'

    if name == "navigate":
        url = a["url"].removeprefix("https://www.")
        parts = [s(url)]
    elif name == "type_text":
        parts = [str(a["element_id"]), s(a["text"])]
    elif name == "check_checkbox":
        parts = [str(a["element_id"]), str(a["check"])]
    elif name == "select_option":
        parts = [str(a["element_id"]), s(a["option"])]
    else:
        parts = [str(a["element_id"])]
    inner = ", ".join(parts)
    plain = re.sub(r"<[^>]+>", "", f"{name}({inner})")
    return f'<span class="fn">{name}</span>({inner})', html.unescape(plain)


def result_text(lead: dict[str, Any], final: bool) -> str:
    first = lead["result"]
    m = re.match(r"Clicked element (\d+) \(\w+: ([^,)]+)", first)
    if lead["tool"] in ("navigate", "navigate_to"):
        msg = "page loaded"
    elif final:
        msg = "journeys and fares"
    elif m:
        label = re.sub(r"\s*\(.*$", "", m.group(2)).strip()
        msg = f"clicked {label if len(label) <= 24 else label[:23] + '…'}"
    elif lead["tool"] == "type_text":
        msg = f"typed into [{lead['args']['element_id']}]"
    elif lead["tool"] == "check_checkbox":
        msg = "unchecked" if not lead["args"]["check"] else "checked"
    else:
        msg = first[:30]
    if final:
        return f'← {html.escape(msg)} <span class="ok">✓</span>'
    return f"← {html.escape(msg)}"


def plan() -> dict[str, Any]:
    steps = json.loads((FRAMES / "steps.json").read_text(encoding="utf-8"))
    groups: list[list[dict[str, Any]]] = []
    for st in steps:
        if st["shown"] or not groups:
            groups.append([st])
        else:
            groups[-1].append(st)
    out = []
    for i, g in enumerate(groups):
        lead, last = g[0], g[-1]
        real = last["end"] - lead["start"]
        play = min(1500.0, max(450.0, real / 3))
        call_html, call_plain = call_text(lead)
        image = next((f"frames/{s['image']}" for s in reversed(g) if s["image"]), None)
        out.append(
            {
                "callHtml": call_html,
                "callPlain": call_plain,
                "resultHtml": result_text(lead, i == len(groups) - 1),
                "target": lead["target"],
                "wallStart": lead["start"],
                "wallEnd": last["end"],
                "play": play,
                "speed": real / play,
                "image": image,
                "url": re.sub(r"\?(.{24}).*", r"?\1…", last["url"].removeprefix("https://")),
            }
        )
    return {"groups": out, "frames": screencast()}


def main() -> None:
    single = int(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == "--frame" else None
    data = plan()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 860, "height": 794})
        page.goto((HERE / "demo.html").as_uri())
        end = page.evaluate("plan => setup(plan)", data)
        if single is not None:
            page.evaluate(f"render({single})")
            out = HERE / f"frame-{single}.png"
            page.screenshot(path=str(out), omit_background=True)
            print(f"wrote {out} (loop is {end / 1000:.1f}s)")
            return
        frames = []
        for i in range(int(end * FPS / 1000)):
            page.evaluate(f"render({i * 1000 / FPS})")
            frame = Image.open(io.BytesIO(page.screenshot(omit_background=True))).convert("RGBA")
            size = (round(frame.width * SCALE), round(frame.height * SCALE))
            frames.append(frame.resize(size, Image.Resampling.LANCZOS))
        browser.close()
    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=1000 // FPS,
        loop=0,
        quality=22,
        alpha_quality=15,
        method=6,
        allow_mixed=False,
    )
    print(f"wrote {OUT} ({len(frames)} frames, {end / 1000:.1f}s, {OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
