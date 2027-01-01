"""Turn the recordings from record.py into the README demo and the docs home page's demos.

Run from the repo root, after record.py:
    uv run python assets/demo/render.py                 # assets/demo.webp (the train journey)
    uv run python assets/demo/render.py --web route     # docs/public/demos/route.webm and .webp
    uv run python assets/demo/render.py --frame MS      # one PNG of that moment of the README demo
    uv run python assets/demo/render.py --web route --frame MS

--web needs ffmpeg with libvpx-vp9. Each journey is its own process, so they can run at the same time.

The page images are real: the browser's screencast and the annotated screenshots the tools
returned. Long waits are fast-forwarded, and the demo shows the speed-up while they are.
"""

import argparse
import base64
import html
import io
import json
import re
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.sync_api import Page, sync_playwright

HERE = Path(__file__).resolve().parent
README_OUT = HERE.parent / "demo.webp"
WEB_OUT = HERE.parents[1] / "docs" / "public" / "demos"
TIMELINES = HERE.parents[1] / "docs" / ".vitepress" / "theme" / "components" / "home" / "demos"
README_FPS = 10
WEB_FPS = 30
# The docs videos are drawn at twice the page's size, so the thin red boxes and their numbers
# stay sharp: video stores colour at half resolution.
WEB_SCALE = 2
# README size: frames are drawn at 860x794 and scaled down, to stay under the repo's 1000 KB cap.
SCALE = 0.85


def call_args(step: dict[str, Any]) -> list[Any]:
    """The arguments worth showing, in order; strings are quoted by the caller."""
    a = step["args"]
    match step["tool"]:
        case "navigate":
            return [re.sub(r"^https://(www\.)?", "", a["url"])]
        case "type_text":
            return [a["element_id"], a["text"]]
        case "check_checkbox":
            return [a["element_id"], a["check"]]
        case _:
            return [a["element_id"]]


def call_text(step: dict[str, Any]) -> tuple[str, str]:
    """The call as shown in the transcript: (html, plain)."""

    def show(v: Any) -> str:
        return f'<span class="s">"{html.escape(v)}"</span>' if isinstance(v, str) else str(v)

    name = step["tool"]
    inner = ", ".join(show(v) for v in call_args(step))
    plain = re.sub(r"<[^>]+>", "", f"{name}({inner})")
    return f'<span class="fn">{name}</span>({inner})', html.unescape(plain)


def result_html(step: dict[str, Any], final: bool) -> str:
    """What the call reported, in a few words."""
    if final:
        return '← journeys and fares <span class="ok">✓</span>'
    match step["tool"]:
        case "navigate":
            note = "page loaded"
        case "type_text":
            note = f"typed into [{step['args']['element_id']}]"
        case "check_checkbox":
            note = "checked" if step["args"]["check"] else "unchecked"
        case _:
            m = re.match(r"Clicked element \d+ \(\w+: ([^,)]+)", step["result"])
            label = re.sub(r"\s*\(.*$", "", m.group(1)).strip() if m else step["result"]
            note = f"clicked {label if len(label) <= 24 else label[:23] + '…'}"
    return f"← {html.escape(note)}"


def plan(journey: str, web: bool) -> dict[str, Any]:
    folder = HERE / "frames" / journey
    saved = json.loads((folder / "steps.json").read_text(encoding="utf-8"))
    groups: list[list[dict[str, Any]]] = []
    for st in saved["steps"]:
        if st["shown"] or not groups:
            groups.append([st])
        else:
            groups[-1].append(st)
    out = []
    for i, g in enumerate(groups):
        lead, last = g[0], g[-1]
        real = last["end"] - lead["start"]
        play = min(1500.0, max(450.0, real / 3))
        call_html, call_plain = ("", "") if web else call_text(lead)
        image = next((f"frames/{journey}/{s['image']}" for s in reversed(g) if s["image"]), None)
        out.append(
            {
                "callHtml": call_html,
                "callPlain": call_plain,
                "resultHtml": "" if web else result_html(lead, i == len(groups) - 1),
                "target": lead["target"],
                "path": lead["path"],
                "viewport": lead["viewport"],
                "wallStart": lead["start"],
                "wallEnd": last["end"],
                "play": play,
                "speed": real / play,
                "image": image,
                "url": re.sub(
                    r"[?#](.{24}).*",
                    r"?\1…",
                    last["url"].removeprefix("https://").replace("#/", ""),
                ),
            }
        )
    frames = [(wall, f"frames/{journey}/{name}") for wall, name in saved["frames"]]
    return {"groups": out, "frames": frames, "web": web}


def extracted(journey: str) -> dict[str, Any] | None:
    """The first rows an extract() call returned, and how many there were."""
    steps = json.loads((HERE / "frames" / journey / "steps.json").read_text("utf-8"))["steps"]
    text = next((s["text"] for s in steps if s["tool"] == "extract"), None)
    if text is None:
        return None
    rows = next(iter(json.loads(text).values()))
    return {"total": len(rows), "rows": rows[:5]}


def timeline(data: dict[str, Any], journey: str, end: float) -> dict[str, Any]:
    """What the home page shows around the video, in seconds of video time."""

    def sec(ms: float) -> float:
        return round(ms / 1000, 2)

    steps = [
        {
            "act": sec(g["tClick"]),
            "played": sec(g["tPlay"]),
            "speed": round(g["speed"], 1),
            "url": g["url"],
        }
        for g in data["groups"]
    ]
    # An extract() is a journey's last call; its rows appear when it returns.
    output = extracted(journey)
    if output:
        output["at"] = steps[-1]["played"]
    return {"duration": sec(end), "steps": steps, "output": output}


def render_readme(page: Page, end: float) -> None:
    frames = []
    for i in range(int(end * README_FPS / 1000)):
        page.evaluate(f"render({i * 1000 / README_FPS})")
        frame = Image.open(io.BytesIO(page.screenshot(omit_background=True))).convert("RGBA")
        size = (round(frame.width * SCALE), round(frame.height * SCALE))
        frames.append(frame.resize(size, Image.Resampling.LANCZOS))
    frames[0].save(
        README_OUT,
        save_all=True,
        append_images=frames[1:],
        duration=1000 // README_FPS,
        loop=0,
        quality=22,
        alpha_quality=15,
        method=6,
        allow_mixed=False,
    )
    kb = README_OUT.stat().st_size // 1024
    print(f"wrote {README_OUT} ({len(frames)} frames, {end / 1000:.1f}s, {kb} KB)")


def render_web(page: Page, journey: str, end: float) -> None:
    WEB_OUT.mkdir(parents=True, exist_ok=True)
    timing = page.evaluate("PLAN")
    # The video opens on the first annotated screenshot, so that is the poster too.
    first = Image.open(HERE / timing["groups"][0]["image"])
    first.convert("RGB").save(WEB_OUT / f"{journey}.webp", lossless=True, method=6)
    video = WEB_OUT / f"{journey}.webm"
    command = (
        f"ffmpeg -y -loglevel error -f image2pipe -c:v png -r {WEB_FPS} -i - "
        "-vf scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p "
        "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv "
        "-c:v libvpx-vp9 -lossless 1 -row-mt 1 -tile-columns 2 -cpu-used 5 -g 240 -an"
    ).split()
    cdp = page.context.new_cdp_session(page)
    capture = {"format": "png", "optimizeForSpeed": True}  # larger PNGs, same pixels, much faster
    seen, shot = None, b""
    with subprocess.Popen([*command, str(video)], stdin=subprocess.PIPE) as ffmpeg:  # nosec B603
        for i in range(int(end * WEB_FPS / 1000)):
            state = page.evaluate(f"render({i * 1000 / WEB_FPS})")
            if state != seen:  # most frames hold still; only draw the ones that change
                seen = state
                shot = base64.b64decode(cdp.send("Page.captureScreenshot", capture)["data"])
            ffmpeg.stdin.write(shot)
    if ffmpeg.returncode:
        raise SystemExit(f"ffmpeg failed with {ffmpeg.returncode}")
    TIMELINES.mkdir(exist_ok=True)
    (TIMELINES / f"{journey}.json").write_text(
        json.dumps(timeline(timing, journey, end), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {video} ({end / 1000:.1f}s, {video.stat().st_size // 1024} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Render the demo recordings.")
    parser.add_argument("--web", metavar="JOURNEY", help="render this journey for the docs site")
    parser.add_argument("--frame", type=int, metavar="MS", help="write one PNG of this moment")
    opts = parser.parse_args()
    journey = opts.web or "train"
    size = {"width": 1280, "height": 800} if opts.web else {"width": 860, "height": 794}
    with sync_playwright() as p:
        # Like the server: the installed Chrome will do if Playwright's Chromium is missing.
        bundled = Path(p.chromium.executable_path).exists()
        browser = p.chromium.launch(channel=None if bundled else "chrome")
        page = browser.new_page(viewport=size, device_scale_factor=WEB_SCALE if opts.web else 1)
        page.goto((HERE / "demo.html").as_uri())
        end = page.evaluate("plan => setup(plan)", plan(journey, bool(opts.web)))
        if opts.frame is not None:
            page.evaluate(f"render({opts.frame})")
            out = HERE / f"frame-{journey}-{opts.frame}.png"
            page.screenshot(path=str(out), omit_background=True)
            print(f"wrote {out} (loop is {end / 1000:.1f}s)")
        elif opts.web:
            render_web(page, journey, end)
        else:
            render_readme(page, end)
        browser.close()


if __name__ == "__main__":
    main()
