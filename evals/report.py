"""Turn episodes.jsonl into a comparison table.

    python3 evals/report.py evals/results/<run>

Only (task, seed) pairs that every server finished are compared, so each column is measured
on the same episodes.
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any

BASE = "browsercontrol"
# DeepSeek's list price for V4.1 Flash in USD per million tokens (models.dev, 2026-12-29). Cost is
# recomputed from tokens because free and subscription routes report zero.
PRICE = {"input": 0.15, "cache_read": 0.003, "cache_write": 0.15, "output": 0.6, "reasoning": 0.6}

Row = dict[str, Any]
Key = tuple[str, int]


def cost(row: Row) -> float:
    return float(sum(row["tokens"][kind] * price for kind, price in PRICE.items())) / 1e6


def tokens_in(row: Row) -> int:
    return sum(row["tokens"][kind] for kind in ("input", "cache_read", "cache_write"))


def tokens_out(row: Row) -> int:
    return int(row["tokens"]["output"] + row["tokens"]["reasoning"])


def wilson(wins: int, n: int) -> tuple[float, float]:
    """95% confidence interval for a success rate."""
    if not n:
        return 0.0, 1.0
    z, p = 1.96, wins / n
    middle = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return max(0.0, (middle - spread) / scale), min(1.0, (middle + spread) / scale)


def mcnemar(only_a: int, only_b: int) -> float:
    """Exact two-sided p-value for paired pass/fail results."""
    n = only_a + only_b
    if not n:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(only_a, only_b) + 1))
    return min(1.0, 2 * tail / float(2**n))


def ratio_interval(pairs: dict[Key, tuple[float, float]]) -> tuple[float, float, float]:
    """Geometric mean of other/base with a 95% bootstrap interval that resamples whole tasks."""
    by_task: dict[str, list[float]] = defaultdict(list)
    for (task, _), (other, base) in pairs.items():
        if other > 0 and base > 0:
            by_task[task].append(math.log(other / base))
    if not by_task:
        return math.nan, math.nan, math.nan
    groups = list(by_task.values())
    rng = random.Random(0)  # nosec B311
    draws = sorted(
        mean([x for g in rng.choices(groups, k=len(groups)) for x in g]) for _ in range(2000)
    )
    centre = mean([x for g in groups for x in g])
    return math.exp(centre), math.exp(draws[50]), math.exp(draws[1949])


def load(out: Path) -> tuple[dict[str, dict[Key, Row]], int]:
    """Latest scored row per episode, by arm, plus how many attempts were lost to errors."""
    by_arm: dict[str, dict[Key, Row]] = defaultdict(dict)
    lost = 0
    path = out / "episodes.jsonl"
    for line in path.read_text().splitlines() if path.is_file() else []:
        row = json.loads(line)
        if row["status"] == "infra":
            lost += 1
        else:
            by_arm[row["arm"]][(row["task"], row["seed"])] = row
    return dict(by_arm), lost


def build_report(by_arm: dict[str, dict[Key, Row]], lost: int) -> str:
    if not by_arm:
        return f"No scored episodes yet ({lost} attempts lost to infrastructure errors).\n"
    shared = set.intersection(*(set(rows) for rows in by_arm.values()))
    order = sorted(by_arm, key=lambda arm: (arm != BASE, arm))
    models = sorted({row["model"] for rows in by_arm.values() for row in rows.values()})
    lines = [
        "# Browser MCP comparison",
        "",
        f"Model: {', '.join(models)}. Agent: OpenCode. Benchmark: MiniWoB++.",
        f"Compared on {len(shared)} episodes that every server finished "
        f"({len({task for task, _ in shared})} tasks). "
        f"{lost} attempts lost to infrastructure errors are excluded.",
        "",
    ]
    if not shared:
        return "\n".join([*lines, "No episode has been finished by every server yet."]) + "\n"
    lines += [
        "| Server | Success | 95% CI | Input tokens | of which cached | Output tokens "
        "| Peak context | Cost per task | Cost per success | Task time | In tools | Steps "
        "| Tool calls | Tool errors |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for arm in order:
        rows = [by_arm[arm][key] for key in shared]
        wins = sum(r["status"] == "pass" for r in rows)
        low, high = wilson(wins, len(rows))
        spent = sum(map(cost, rows))
        total_in = sum(map(tokens_in, rows))
        cached = sum(r["tokens"]["cache_read"] for r in rows) / total_in if total_in else 0
        calls = sum(r["tool_calls"] for r in rows)
        errors = sum(r["tool_errors"] for r in rows)
        lines.append(
            f"| {arm} | {wins}/{len(rows)} ({wins / len(rows):.0%}) | {low:.0%}-{high:.0%} "
            f"| {mean(map(tokens_in, rows)):,.0f} | {cached:.0%} "
            f"| {mean(map(tokens_out, rows)):,.0f} "
            f"| {median(r['peak_context'] for r in rows):,.0f} "
            f"| ${spent / len(rows):.5f} | {f'${spent / wins:.5f}' if wins else '-'} "
            f"| {median(r['agent_s'] for r in rows):.1f}s "
            f"| {median(r['tool_s'] for r in rows):.1f}s "
            f"| {mean(r['steps'] for r in rows):.1f} | {calls / len(rows):.1f} "
            f"| {errors / calls if calls else 0:.0%} |"
        )
    lines += [
        "",
        "Tokens, cost, steps and tool calls are means; times and context are medians. Task time "
        "starts at the first model step: OpenCode's own start-up varies by 25 s at random.",
    ]

    others = [arm for arm in order if arm != BASE]
    if BASE in by_arm and others:
        lines += [
            "",
            f"## Paired against {BASE}",
            "",
            "Ratios are server / browsercontrol on the same episode (below 1 means the other "
            "server used less), with 95% intervals. The first ratios count every episode; the "
            "last only those both servers passed.",
            "",
            "| Server | Only it passed | Only browsercontrol passed | p | Input tokens | Cost "
            "| Task time | Input tokens, both passed |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for arm in others:
            pairs = {key: (by_arm[arm][key], by_arm[BASE][key]) for key in shared}
            passed = {k: tuple(r["status"] == "pass" for r in p) for k, p in pairs.items()}
            gain = sum(p == (True, False) for p in passed.values())
            loss = sum(p == (False, True) for p in passed.values())
            both = {k: p for k, p in pairs.items() if all(passed[k])}
            cells = [
                _ratio(pairs, tokens_in),
                _ratio(pairs, cost),
                _ratio(pairs, lambda r: r["agent_s"]),
                _ratio(both, tokens_in),
            ]
            lines.append(
                f"| {arm} | {gain} | {loss} | {mcnemar(gain, loss):.3f} | {' | '.join(cells)} |"
            )

    categories = sorted({by_arm[order[0]][key]["category"] for key in shared})
    lines += ["", "## Success by category", "", f"| Category | {' | '.join(order)} |"]
    lines.append("|---" * (len(order) + 1) + "|")
    for category in categories:
        keys = [k for k in shared if by_arm[order[0]][k]["category"] == category]
        wins_by_arm = [sum(by_arm[a][k]["status"] == "pass" for k in keys) for a in order]
        lines.append(f"| {category} | {' | '.join(f'{w}/{len(keys)}' for w in wins_by_arm)} |")

    statuses = sorted({by_arm[a][k]["status"] for a in order for k in shared})
    lines += ["", "## Outcomes", "", f"| Outcome | {' | '.join(order)} |"]
    lines.append("|---" * (len(order) + 1) + "|")
    for status in statuses:
        counts = [str(sum(by_arm[a][k]["status"] == status for k in shared)) for a in order]
        lines.append(f"| {status} | {' | '.join(counts)} |")
    return "\n".join(lines) + "\n"


def _ratio(pairs: dict[Key, tuple[Row, Row]], measure: Any) -> str:
    centre, low, high = ratio_interval({k: (measure(a), measure(b)) for k, (a, b) in pairs.items()})
    return "-" if math.isnan(centre) else f"{centre:.2f}x ({low:.2f}-{high:.2f})"


def write_report(out: Path) -> str:
    text = build_report(*load(out))
    (out / "report.md").write_text(text)
    return text


if __name__ == "__main__":
    print(write_report(Path(sys.argv[1])))
