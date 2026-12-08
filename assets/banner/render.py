"""Render a banner HTML file to PNG (the README header).

Run from the repo root:
    uv run python assets/banner/render.py                     # banner.html -> assets/banner.png
    uv run python assets/banner/render.py SRC.html OUT.png    # any other source
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent


def render(src: Path, out: Path) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 560}, device_scale_factor=1.25)
        page.goto(src.resolve().as_uri())
        page.wait_for_load_state("networkidle")
        size = page.evaluate("[document.body.clientWidth, document.body.clientHeight]")
        page.set_viewport_size({"width": size[0], "height": size[1]})
        page.screenshot(path=str(out))
        browser.close()
    print(f"wrote {out}")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        render(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        render(HERE / "banner.html", HERE.parent / "banner.png")
