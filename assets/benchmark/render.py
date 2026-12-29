"""Draw the README's benchmark table: assets/benchmark-{light,dark}[-es].png.

    uv run python assets/benchmark/render.py

The numbers come from the reports that evals/run.py writes. Change them here, in both READMEs'
image descriptions, and in the text tables together.
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

ASSETS = Path(__file__).resolve().parent.parent
SERVERS = ("BrowserControl", "Playwright MCP", "Chrome DevTools MCP")

# (name, detail, value and small print per server). The first server is the highlighted one.
ROWS = {
    "en": [
        ("Task success", "MiniWoB++, 34 tasks &times; 3 rounds", ("98.0%", "100 / 102"), ("95.1%", "97 / 102"), ("91.2%", "93 / 102")),
        ("Steps", "Mean per task, lower is better", ("6.7",), ("10.5",), ("11.0",)),
        ("Task time", "Median, lower is better", ("14.4s",), ("21.0s",), ("23.2s",)),
        ("Input tokens", "Mean per task, lower is better", ("69.1K",), ("90.6K",), ("153.1K",)),
        ("Cost", "Mean per task at list price, lower is better", ("$0.0023",), ("$0.0024",), ("$0.0036",)),
    ],
    "es": [
        ("Tareas superadas", "MiniWoB++, 34 tareas &times; 3 rondas", ("98,0 %", "100 / 102"), ("95,1 %", "97 / 102"), ("91,2 %", "93 / 102")),
        ("Pasos", "Media por tarea, menos es mejor", ("6,7",), ("10,5",), ("11,0",)),
        ("Tiempo", "Mediana por tarea, menos es mejor", ("14,4 s",), ("21,0 s",), ("23,2 s",)),
        ("Tokens de entrada", "Media por tarea, menos es mejor", ("69,1 K",), ("90,6 K",), ("153,1 K",)),
        ("Coste", "Media por tarea a precio de lista, menos es mejor", ("0,0023 $",), ("0,0024 $",), ("0,0036 $",)),
    ],
}  # fmt: skip

THEMES = {
    "light": "--bg:#faf9f7;--card:#fff;--line:#e8e5e0;--text:#1a1917;--dim:#77736c;"
    "--tint:#fdf0ee;--edge:#ef4444",
    "dark": "--bg:#141413;--card:#1c1b1a;--line:#33312e;--text:#f3f1ed;--dim:#9a958d;"
    "--tint:#2e1d1b;--edge:#f0625c",
}

CSS = """
* { box-sizing: border-box; margin: 0 }
body { width: 1200px; background: transparent; color: var(--text);
  font-family: Inter, "Ubuntu Sans", "Liberation Sans", Arial, sans-serif }
#card { background: var(--bg); padding: 28px 32px 32px; border: 1px solid var(--line);
  border-radius: 20px }
table { width: 100%; border-collapse: separate; border-spacing: 0; table-layout: fixed }
th, td { text-align: center; padding: 20px 12px; border-bottom: 1px solid var(--line);
  vertical-align: middle }
col.name { width: 37% }
thead th { font-size: 21px; font-weight: 600; padding: 24px 8px; white-space: nowrap }
tbody th { text-align: left; padding-left: 8px; font-size: 22px; font-weight: 600 }
small { display: block; margin-top: 5px; font-size: 16px; font-weight: 400; color: var(--dim) }
td { font-size: 25px; font-variant-numeric: tabular-nums }
.own { background: var(--tint); font-weight: 700; border-left: 2px solid var(--edge);
  border-right: 2px solid var(--edge) }
thead .own { border-top: 2px solid var(--edge); border-radius: 14px 14px 0 0 }
tbody tr:last-child > * { border-bottom: 0 }
tbody tr:last-child .own { border-bottom: 2px solid var(--edge); border-radius: 0 0 14px 14px }
"""


def page(lang: str, theme: str) -> str:
    def cell(value: str, note: str = "") -> str:
        return value + (f"<small>{note}</small>" if note else "")

    head = "".join(f"<th{' class=own' if i == 0 else ''}>{s}</th>" for i, s in enumerate(SERVERS))
    body = ""
    for name, detail, *values in ROWS[lang]:
        cells = "".join(
            f"<td{' class=own' if i == 0 else ''}>{cell(*v)}</td>" for i, v in enumerate(values)
        )
        body += f"<tr><th>{name}<small>{detail}</small></th>{cells}</tr>"
    return (
        f"<html lang={lang}><style>:root{{{THEMES[theme]}}}{CSS}</style><body><div id=card><table>"
        f"<col class=name><col><col><col><thead><tr><th></th>{head}</tr></thead>"
        f"<tbody>{body}</tbody></table></div></body></html>"
    )


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        tab = browser.new_page(device_scale_factor=2, viewport={"width": 1200, "height": 900})
        for lang in ROWS:
            for theme in THEMES:
                tab.set_content(page(lang, theme))
                suffix = "" if lang == "en" else f"-{lang}"
                out = ASSETS / f"benchmark-{theme}{suffix}.png"
                tab.locator("#card").screenshot(path=out, omit_background=True)
        browser.close()


if __name__ == "__main__":
    main()
