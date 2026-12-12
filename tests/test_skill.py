"""Keep the agent skill (skills/browsercontrol/SKILL.md) in step with the registered tools.

Agents copy the skill's calls verbatim, so a renamed tool or parameter there becomes a
failed tool call in every session that loads the skill.
"""

import re
from pathlib import Path

import pytest

from browsercontrol.server import mcp

SKILL = Path(__file__).resolve().parent.parent / "skills" / "browsercontrol" / "SKILL.md"

FENCED = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
INLINE = re.compile(r"`([^`\n]+)`")
CALL = re.compile(r"\b(\w+)\(")
KEYWORD = re.compile(r"(?<![\w.-])(\w+)=")
# Calls the skill names that are not BrowserControl tools.
NOT_TOOLS = {"expect"}


def _code() -> list[str]:
    """The skill's fenced code blocks and inline code spans."""
    text = SKILL.read_text()
    blocks = FENCED.findall(text)
    prose = FENCED.sub("", text)
    return blocks + INLINE.findall(prose)


def _calls(code: str) -> list[tuple[str, str]]:
    """Each ``name(args)`` in ``code`` as (name, args), parentheses balanced."""
    calls = []
    for match in CALL.finditer(code):
        depth, end = 1, match.end()
        while end < len(code) and depth:
            depth += {"(": 1, ")": -1}.get(code[end], 0)
            end += 1
        calls.append((match.group(1), code[match.end() : end - 1]))
    return calls


@pytest.mark.asyncio
async def test_skill_calls_name_registered_tools_and_parameters() -> None:
    params = {
        tool.name: set(tool.parameters.get("properties", {})) for tool in await mcp.list_tools()
    }
    calls = [call for code in _code() for call in _calls(code) if call[0] not in NOT_TOOLS]
    assert calls, "found no tool calls in SKILL.md; has the file moved?"

    unknown = {name for name, _ in calls if name not in params}
    assert not unknown, f"SKILL.md calls tools that do not exist: {sorted(unknown)}"

    bad = {
        f"{name}({kw}=)"
        for name, args in calls
        for kw in KEYWORD.findall(args)
        if kw not in params[name]
    }
    assert not bad, f"SKILL.md passes parameters these tools do not take: {sorted(bad)}"
