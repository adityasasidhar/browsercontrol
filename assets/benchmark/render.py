"""Draw the README's benchmark charts: assets/benchmark-{light,dark}[-es].png.

    uv run python assets/benchmark/render.py

The numbers come from docs/.vitepress/theme/benchmarks.json, which the docs site's chart reads too.
Both READMEs' image descriptions and docs/concepts/comparison.md repeat them: change them together.
"""

import json
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT / "docs/.vitepress/theme/benchmarks.json").read_text())

TEXT = {
    "en": {
        "real": ("REAL", "100 everyday tasks on working copies of popular sites"),
        "miniwob": ("MiniWoB++", "34 small web tasks, three rounds each"),
        "metrics": (
            ("Tasks passed", "Higher is better"),
            ("Steps", "Mean, lower is better"),
            ("Input tokens", "Mean, lower is better"),
            ("Cost", "Mean, lower is better"),
            ("Time", "Median, lower is better"),
        ),
    },
    "es": {
        "real": ("REAL", "100 tareas cotidianas en copias funcionales de sitios populares"),
        "miniwob": ("MiniWoB++", "34 tareas web pequeñas, tres rondas cada una"),
        "metrics": (
            ("Tareas superadas", "Más es mejor"),
            ("Pasos", "Media, menos es mejor"),
            ("Tokens de entrada", "Media, menos es mejor"),
            ("Coste", "Media, menos es mejor"),
            ("Tiempo", "Mediana, menos es mejor"),
        ),
    },
}

THEMES = {
    "light": "--bg:#faf9f7;--card:#fff;--line:#e8e5e0;--base:#cfcac2;--text:#1a1917;--dim:#6f6b64;"
    "--s0:#ef4444;--s1:#8d929c;--s2:#cbced5",
    "dark": "--bg:#141413;--card:#1c1b1a;--line:#33312e;--base:#4a4743;--text:#f3f1ed;--dim:#a39e96;"
    "--s0:#f0625c;--s1:#a2a7b1;--s2:#565b65",
}

CSS = """
* { box-sizing: border-box; margin: 0 }
body { width: 1200px; background: transparent; color: var(--text);
  font-family: Inter, "Ubuntu Sans", "Liberation Sans", Arial, sans-serif }
#card { background: var(--bg); padding: 28px; border: 1px solid var(--line); border-radius: 20px }
.legend { display: flex; gap: 34px; padding: 0 6px 20px; font-size: 21px; color: var(--dim) }
.legend span { display: flex; align-items: center; gap: 11px }
.legend i { width: 18px; height: 18px; border-radius: 4px; background: var(--fill) }
.legend .s0 { font-weight: 700; color: var(--text) }
.s0 { --fill: var(--s0) } .s1 { --fill: var(--s1) } .s2 { --fill: var(--s2) }
section { background: var(--card); border: 1px solid var(--line); border-radius: 14px;
  padding: 24px 26px 28px }
section + section { margin-top: 18px }
h2 { font-size: 26px; font-weight: 700 }
h2 small { margin-left: 10px; font-size: 18px; font-weight: 400; color: var(--dim) }
.metrics { display: grid; grid-template-columns: repeat(5, 1fr); gap: 30px; margin-top: 22px }
h3 { font-size: 19px; font-weight: 650; white-space: nowrap }
h3 small { display: block; margin-top: 3px; font-size: 15px; font-weight: 400; color: var(--dim) }
.plot { display: flex; gap: 7px; height: 230px; margin-top: 16px;
  border-bottom: 2px solid var(--base) }
.plot div { flex: 1 1 0; display: flex; flex-direction: column; justify-content: flex-end;
  align-items: center }
.plot b { height: 29px; font-size: 16.5px; font-weight: 500; white-space: nowrap;
  color: var(--dim); font-variant-numeric: tabular-nums }
.plot .s0 b { font-weight: 750; color: var(--text) }
.plot i { width: 100%; border-radius: 5px 5px 0 0; background: var(--fill) }
"""


def tokens(value: float) -> str:
    return f"{value / 1e6:.2f}M" if value >= 1e6 else f"{value / 1e3:.0f}K"


def columns(suite: dict[str, Any], lang: str) -> list[tuple[list[float], float, list[str]]]:
    """Values, the top of the scale, and labels for each metric, in the order of TEXT."""
    passed = [100 * n / suite["runs"] for n in suite["passed"]]
    rows: list[tuple[list[float], float, list[str]]] = [
        (passed, 100, [f"{v:.0f}%" for v in passed])
    ]
    for key, show in (
        ("steps", lambda v: f"{v:.1f}"),
        ("tokens", tokens),
        ("cost", lambda v: f"${v:.4f}"),
        ("seconds", lambda v: f"{v:.1f}s" if v < 60 else f"{v:.0f}s"),
    ):
        rows.append((suite[key], max(suite[key]), [show(v) for v in suite[key]]))
    if lang == "es":

        def local(label: str) -> str:
            label = label.replace(".", ",")
            if label.startswith("$"):
                return label[1:] + " $"
            return label[:-1] + " " + label[-1] if label[-1] in "%KMs" else label

        rows = [(values, top, [local(s) for s in labels]) for values, top, labels in rows]
    return rows


def page(lang: str, theme: str) -> str:
    text: dict[str, Any] = TEXT[lang]
    legend = "".join(
        f"<span class=s{i}><i></i>{name}</span>" for i, name in enumerate(DATA["servers"])
    )
    body = ""
    for suite in DATA["suites"]:
        title, detail = text[suite["id"]]
        charts = ""
        for (name, note), (values, top, labels) in zip(
            text["metrics"], columns(suite, lang), strict=True
        ):
            bars = "".join(
                f'<div class=s{i}><b>{label}</b><i style="height:calc((100% - 29px)*{v / top})"></i>'
                "</div>"
                for i, (v, label) in enumerate(zip(values, labels, strict=True))
            )
            charts += f"<div><h3>{name}<small>{note}</small></h3><div class=plot>{bars}</div></div>"
        body += (
            f"<section><h2>{title}<small>{detail}</small></h2>"
            f"<div class=metrics>{charts}</div></section>"
        )
    return (
        f"<html lang={lang}><style>:root{{{THEMES[theme]}}}{CSS}</style><body><div id=card>"
        f"<div class=legend>{legend}</div>{body}</div></body></html>"
    )


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        tab = browser.new_page(device_scale_factor=2, viewport={"width": 1200, "height": 900})
        for lang in TEXT:
            for theme in THEMES:
                tab.set_content(page(lang, theme))
                suffix = "" if lang == "en" else f"-{lang}"
                out = ROOT / "assets" / f"benchmark-{theme}{suffix}.png"
                tab.locator("#card").screenshot(path=out, omit_background=True)
        browser.close()


if __name__ == "__main__":
    main()
