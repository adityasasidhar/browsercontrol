"""The benchmark harness: grading, event parsing, and the comparison report."""

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from evals import arms, real, report, run, tasks
from evals.site import PAGES, Site


@pytest.fixture
def html_root(tmp_path: Path) -> Path:
    (tmp_path / "core").mkdir()
    (tmp_path / "miniwob").mkdir()
    (tmp_path / "core" / "core.js").write_text("var core = {};")
    (tmp_path / "miniwob" / "click-test.html").write_text("<p>task</p>")
    return tmp_path


def fetch(url: str, data: bytes | None = None) -> str:
    with urllib.request.urlopen(url, data, timeout=5) as response:
        return response.read().decode()


def test_site_serves_the_seeded_task_and_keeps_the_first_result(html_root: Path) -> None:
    with Site(html_root) as site:
        url = site.add("tok", "click-test", 7)
        assert fetch(url) == "<p>task</p>"
        script = fetch(url.replace("miniwob/click-test.html", "core/core.js"))
        assert 'seedrandom("seed-7")' in script
        assert "/result/tok" in script
        result = url.split("/t/")[0] + "/result/tok"
        fetch(result, b'{"reward": -1, "reason": null}')
        fetch(result, b'{"reward": 1, "reason": null}')
        assert site.episodes["tok"].loads == 1
        assert site.episodes["tok"].result == {"reward": -1, "reason": None}


def test_site_refuses_unknown_tasks_and_tokens(html_root: Path) -> None:
    with Site(html_root) as site:
        with pytest.raises(ValueError, match="unknown MiniWoB"):
            site.add("tok", "missing", 0)
        url = site.add("tok", "click-test", 0)
        with pytest.raises(urllib.error.HTTPError):
            fetch(url.replace("/t/tok/", "/t/other/"))


def step(stamp: int, **tokens: int) -> str:
    cache = {"read": tokens.pop("read", 0), "write": 0}
    part = {"cost": 0.5, "tokens": {**tokens, "cache": cache}}
    return json.dumps({"type": "step_finish", "timestamp": stamp, "part": part})


def tool(status: str, sent: dict[str, str], start: int, end: int) -> str:
    state = {"status": status, "input": sent, "time": {"start": start, "end": end}}
    part = {"tool": "br_click", "state": state}
    return json.dumps({"type": "tool_use", "timestamp": end, "part": part})


def test_parse_events_totals_tokens_time_and_tools() -> None:
    parsed = run.parse_events(
        [
            "not json",
            json.dumps({"type": "step_start", "timestamp": 12_000}),
            step(13_000, input=100, output=10, reasoning=5),
            tool("completed", {"element_id": "1"}, 13_000, 13_500),
            tool("error", {"element_id": "2"}, 14_000, 14_250),
            step(16_000, input=20, output=1, reasoning=0, read=100),
        ],
        launched=10.0,
    )
    assert parsed["tokens"] == {
        "input": 120,
        "cache_read": 100,
        "cache_write": 0,
        "output": 11,
        "reasoning": 5,
    }
    assert (parsed["steps"], parsed["tool_calls"], parsed["tool_errors"]) == (2, 2, 1)
    assert (parsed["peak_context"], parsed["tool_s"]) == (120, 0.75)
    assert (parsed["startup_s"], parsed["agent_s"]) == (2.0, 4.0)
    assert not parsed["cheated"]


@pytest.mark.parametrize(
    ("change", "reward", "loads", "late", "expected"),
    [
        ({}, 1, 1, False, "pass"),
        ({}, 0.5, 1, False, "fail"),
        ({}, -1, 1, False, "fail"),
        ({"cheated": True}, 1, 1, False, "cheated"),
        ({"error": "provider.quota: spent"}, None, 1, False, "infra"),
        ({"error": "late error"}, 1, 1, False, "pass"),
        ({"steps": 0, "tool_calls": 0}, None, 0, True, "infra"),
        ({"tools": {}}, None, 0, False, "infra"),  # the server started too late
        ({"tools": {"read": 1}}, None, 0, True, "infra"),
        ({}, None, 0, False, "no-page"),
        ({}, None, 1, True, "timeout"),
        ({}, None, 1, False, "no-answer"),
    ],
)
def test_outcome(change: dict, reward: float | None, loads: int, late: bool, expected: str) -> None:
    parsed = {"cheated": False, "error": None, "steps": 2, "tool_calls": 1}
    parsed = {**parsed, "tools": {"br_click": 1}, **change}
    result = None if reward is None else {"reward": reward}
    assert run.outcome(parsed, result, loads, late) == expected


@pytest.mark.parametrize(
    ("errors", "attempts"),
    [
        ([None], 1),
        ([run.NOT_READY, None], 2),
        ([run.NOT_READY] * 5, run.ATTEMPTS),
        (["provider.quota: spent"], 1),
    ],
)
def test_only_a_late_server_repeats_the_episode(errors: list, attempts: int) -> None:
    runner = object.__new__(run.Runner)
    runner.stop, runner.retry_wait, made = threading.Event(), 0.0, []

    def attempt(*episode: object) -> str | None:
        made.append(episode)
        return errors[len(made) - 1]

    runner.attempt = attempt
    runner.episode("click-test", 0, "playwright")
    assert made == [("click-test", 0, "playwright")] * attempts


def test_a_late_server_does_not_stop_the_run() -> None:
    assert not any(word in run.NOT_READY for word in run.FATAL)


def test_scripted_score_changes_are_flagged() -> None:
    sent = {"script": "core.endEpisode(1)"}
    assert run.parse_events([tool("completed", sent, 1, 2)], 0.0)["cheated"]


def test_agent_gets_only_the_browser_and_file_reading() -> None:
    config = run.opencode_config({"type": "local"}, 30, {})
    rules = config["agents"]["eval"]["permissions"]
    assert rules[0] == {"action": "*", "resource": "*", "effect": "deny"}
    assert [rule["action"] for rule in rules[1:]] == ["read", "br_*"]
    assert config["mcp"]["servers"]["br"]["codemode"] is False


def test_every_arm_uses_the_same_browser_and_viewport(tmp_path: Path) -> None:
    for arm in (*arms.ARMS, *arms.EXTRA_ARMS):
        config = json.dumps(arms.server_config(arm, "/opt/chrome", tmp_path))
        assert "/opt/chrome" in config
        assert "1280" in config
        assert "720" in config
    with pytest.raises(ValueError, match="unknown arm"):
        arms.server_config("nope", "/opt/chrome", tmp_path)


def test_suites_have_no_duplicates() -> None:
    for name in tasks.SUITES:
        names = tasks.suite_tasks(name)
        assert len(names) == len(set(names))


def row(arm: str, seed: int, status: str, tokens: int) -> dict:
    return {
        "task": "t",
        "category": "click",
        "seed": seed,
        "arm": arm,
        "model": "m",
        "status": status,
        "agent_s": 1.0,
        "tool_s": 0.5,
        "steps": 2,
        "tool_calls": 2,
        "tool_errors": 0,
        "peak_context": tokens,
        "tokens": {
            "input": tokens,
            "cache_read": 0,
            "cache_write": 0,
            "output": 10,
            "reasoning": 0,
        },
    }


def test_report_compares_only_shared_episodes(tmp_path: Path) -> None:
    rows = [
        row("browsercontrol", 0, "infra", 1),
        row("browsercontrol", 0, "pass", 1000),
        row("browsercontrol", 1, "pass", 1000),
        row("playwright", 0, "fail", 2000),
    ]
    (tmp_path / "episodes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    text = report.write_report(tmp_path)
    assert "Compared on 1 episodes" in text
    assert "1 attempts lost" in text
    assert "| browsercontrol | 1/1 (100%)" in text
    assert "| playwright | 0 | 1 | 1.000 | 2.00x (2.00-2.00)" in text
    assert run.finished(tmp_path) == {
        ("t", 0, "browsercontrol"),
        ("t", 1, "browsercontrol"),
        ("t", 0, "playwright"),
    }


def test_statistics() -> None:
    low, high = report.wilson(8, 10)
    assert (round(low, 2), round(high, 2)) == (0.49, 0.94)
    assert report.mcnemar(0, 6) == pytest.approx(0.03125)
    assert report.mcnemar(0, 0) == 1.0


def test_own_pages_are_served(html_root: Path) -> None:
    pages = {path.stem for path in PAGES.glob("*.html")}
    assert pages == set(tasks.suite_tasks("tools"))
    with Site(html_root) as site:
        for page in pages:
            assert "genProblem" in fetch(site.add(page, page, 0))


def test_browsercontrol_variants_differ_by_one_setting(tmp_path: Path) -> None:
    def settings(arm: str) -> set[tuple[str, str]]:
        return set(arms.server_config(arm, "/opt/chrome", tmp_path)["environment"].items())

    base = settings("browsercontrol")
    assert settings("browsercontrol-text") - base == {("BROWSER_RESPONSE_MODE", "text")}
    assert settings("browsercontrol-core") - base == {("BROWSER_TOOLSETS", "core")}
    assert settings("browsercontrol-on-demand") - base == {("BROWSER_TOOL_LOADING", "on-demand")}


def test_real_leaves_out_sites_that_are_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "tasks").mkdir()
    for name, site in (("gomail-1", "gomail"), ("zilloft-1", "zilloft")):
        task = {"id": name, "website": {"id": site}}
        (tmp_path / "tasks" / f"{name}.json").write_text(json.dumps(task))
    monkeypatch.setattr(real, "V2", tmp_path)
    assert list(real.load_tasks()) == ["gomail-1"]


@pytest.mark.parametrize(("sent", "passed"), [(1, True), (0, False)])
def test_real_needs_every_script_to_accept_the_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: int, passed: bool
) -> None:
    scripts = tmp_path / "eval_scripts"
    scripts.mkdir()
    (scripts / "always.py").write_text("print('SUCCESS')")
    (scripts / "sent.py").write_text(
        "import json, sys\nprint('SUCCESS' if json.load(open(sys.argv[1]))['sent'] else 'FAILURE')"
    )
    monkeypatch.setattr(real, "V2", tmp_path)
    task = {"evals": [{"script": "always.py"}, {"script": "sent.py"}]}
    assert real.score(task, json.dumps({"sent": sent}), tmp_path) is passed


def test_real_flags_reading_or_changing_the_saved_state() -> None:
    line = tool("completed", {"url": "https://site.example/finish"}, 1, 2)
    assert run.parse_events([line], 0, real.CHEATS)["cheated"]
    assert not run.parse_events([line], 0)["cheated"]


def test_every_arm_can_keep_its_profile(tmp_path: Path) -> None:
    for arm in arms.ARMS:
        server = arms.server_config(arm, "/chrome", tmp_path, keep_profile=True)
        assert str(tmp_path / "profile") in json.dumps(server).replace("\\\\", "\\")
        assert "--isolated" not in server["command"]


def test_benchmark_numbers_agree_everywhere() -> None:
    root = Path(__file__).parent.parent
    data = json.loads((root / "docs/.vitepress/theme/benchmarks.json").read_text("utf-8"))
    page = (root / "docs/concepts/comparison.md").read_text("utf-8")
    english = (root / "README.md").read_text("utf-8")
    spanish = (root / "README.es-ES.md").read_text("utf-8")
    for suite in data["suites"]:
        rows = (
            [f"{n}/{suite['runs']}" for n in suite["passed"]],
            [f"{n:.1f}" for n in suite["steps"]],
            [f"{n:,}" for n in suite["tokens"]],
            [f"${n:.4f}" for n in suite["cost"]],
            [f"{n:.1f}s" for n in suite["seconds"]],
        )
        for row in rows:
            assert " | ".join(row) in page
        assert ", ".join(rows[1]) in english
        assert ", ".join(rows[3]) in english
        for cost in suite["cost"]:
            assert f"{cost:.4f} $".replace(".", ",") in spanish
