"""Generated URL matchers accept the same URLs as url_matches did in the agent's session.

verify(url=...) and mock_route read a pattern with url_matches: ``re:<regex>``, an
fnmatch glob where ``*`` also crosses ``/``, or a plain substring. A string would
mean something else to Playwright, so every rendered matcher must be a regex
that agrees with url_matches, in Python and in JavaScript (run in Node).
"""

import ast
import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from browsercontrol.session import url_matches
from tests.test_codegen import rendered

# (pattern, URL): the generated matcher must agree with url_matches on each.
URL_CASES = [
    ("*/api/data", "http://127.0.0.1:8000/api/data"),
    ("*/api/data", "http://127.0.0.1:8000/v1/api/data"),
    ("*/api/data", "http://127.0.0.1:8000/api/data?x=1"),
    ("**/api/*", "https://x.com/api/users/1"),
    ("*.png", "https://cdn.x.com/img/a.png"),
    ("https://x.com/a?c", "https://x.com/abc"),
    ("https://x.com/a?c", "https://x.com/a/c/d"),
    ("**/item[0-9]", "https://x.com/item7"),
    ("**/item[0-9]", "https://x.com/itemx"),
    ("**/item[!0-9]", "https://x.com/itemx"),
    ("**/item[!0-9]", "https://x.com/item7"),
    ("**/a[]]b", "https://x.com/a]b"),
    ("**/a[^]b", "https://x.com/a^b"),
    ("**/a[b*", "https://x.com/a[bcd"),
    ("**/{a,b}", "https://x.com/{a,b}"),
    ("**/{a,b}", "https://x.com/a"),
    ("/api/", "https://x.com/api/users/1"),
    ("/api/", "https://x.com/web"),
    ("api/users", "https://x.com/v1/api/users/42"),
    ("x.com/a.b", "https://x.com/a.b/c"),
    ("x.com/a.b", "https://x.com/aXb/c"),
    ("re:users/\\d+$", "https://x.com/users/12"),
    ("re:users/\\d+$", "https://x.com/users/me"),
]


def _python_matcher(node: ast.expr) -> Any:
    """Evaluate a generated matcher: a string literal, or re.compile/re.escape around one."""
    if isinstance(node, ast.Constant):
        return node.value
    assert isinstance(node, ast.Call), ast.unparse(node)
    func = ast.unparse(node.func)
    inner = _python_matcher(node.args[0])
    if func == "re.escape":
        return re.escape(inner)
    assert func == "re.compile", func
    return re.compile(inner)


def _python_url_matcher(action: dict[str, Any]) -> Any:
    (line,) = rendered(action)
    call = ast.parse(line, mode="eval").body
    assert isinstance(call, ast.Call)
    return _python_matcher(call.args[0])


def _typescript_url_regex(action: dict[str, Any]) -> str:
    (line,) = rendered(action, "typescript")
    found = re.search(r'(?:route|toHaveURL)\(new RegExp\(("(?:[^"\\]|\\.)*")\)', line)
    assert found, f"not a RegExp matcher: {line}"
    return str(json.loads(found.group(1)))


def _url_actions(pattern: str) -> list[dict[str, Any]]:
    return [
        {"action": "assert_url", "pattern": pattern},
        {"action": "mock", "pattern": pattern, "abort": True},
    ]


class TestUrlMatchers:
    """A string matcher would mean something else to Playwright: to_have_url compares
    the whole URL exactly, and route() reads its own glob syntax, where ``*`` stops at
    ``/``. So every matcher is a regex that accepts what url_matches accepted."""

    @pytest.mark.parametrize(("pattern", "url"), URL_CASES)
    def test_python_matcher_agrees_with_url_matches(self, pattern: str, url: str) -> None:
        for action in _url_actions(pattern):
            matcher = _python_url_matcher(action)
            assert isinstance(matcher, re.Pattern), f"{action['action']}: {matcher!r}"
            assert (matcher.search(url) is not None) is url_matches(pattern, url), action

    @pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
    def test_typescript_matcher_agrees_with_url_matches(self) -> None:
        cases = [
            {"regex": _typescript_url_regex(action), "url": url, "want": url_matches(pattern, url)}
            for pattern, url in URL_CASES
            for action in _url_actions(pattern)
        ]
        script = (
            "const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            "const bad = cases.filter(c => new RegExp(c.regex).test(c.url) !== c.want);"
            "process.stdout.write(JSON.stringify(bad));"
        )
        result = subprocess.run(
            ["node", "-e", script],
            input=json.dumps(cases),
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == []
