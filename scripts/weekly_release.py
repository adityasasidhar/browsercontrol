"""Plan and prepare the weekly automatic release (.github/workflows/weekly-release.yml).

A release is due when a ``feat:`` or ``fix:`` commit landed since the last ``v*`` tag.
Any ``feat:`` makes it a minor bump, otherwise a patch bump. A breaking change
(``feat!:``, ``BREAKING CHANGE:``) is never released automatically: cut it by hand.

Usage:
    python3 scripts/weekly_release.py plan            # prints version=X.Y.Z, or version= to skip
    python3 scripts/weekly_release.py apply X.Y.Z     # bump manifests and CHANGELOG.md

``apply`` leaves ``pyproject.toml`` and ``uv.lock`` to ``uv version X.Y.Z``.
"""

from __future__ import annotations

import argparse
import datetime
import re
import subprocess  # nosec B404 - runs git with fixed arguments
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Files that carry their own copy of the version (see docs/project/contributing.md#release).
MANIFESTS = (
    "plugin.json",
    "package.json",
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    "server.json",
    "extension/firefox/addon/manifest.json",
)

_CONVENTIONAL = re.compile(r"^(?P<type>[a-z]+)(?:\([^)]*\))?(?P<bang>!)?: (?P<text>.+)$")
_BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)


def parse_commit(subject: str, body: str = "") -> tuple[str, bool, str]:
    """``(type, breaking, text)`` of a Conventional Commit; type is ``""`` if it isn't one."""
    match = _CONVENTIONAL.match(subject.strip())
    if not match:
        return "", False, subject.strip()
    breaking = bool(match["bang"]) or bool(_BREAKING_FOOTER.search(body))
    return match["type"], breaking, match["text"]


def next_version(current: str, commits: list[tuple[str, str]]) -> tuple[str | None, str]:
    """The version to release after ``current`` given ``(subject, body)`` commits, and why."""
    parsed = [parse_commit(subject, body) for subject, body in commits]
    if any(breaking for _, breaking, _ in parsed):
        return None, "a breaking change landed; release it by hand"
    types = {kind for kind, _, _ in parsed}
    major, minor, patch = (int(part) for part in current.split("."))
    if "feat" in types:
        return f"{major}.{minor + 1}.0", "feat: commits landed"
    if "fix" in types:
        return f"{major}.{minor}.{patch + 1}", "fix: commits landed"
    return None, "no feat: or fix: commits since the last release"


def release_changelog(text: str, version: str, date: str, commits: list[tuple[str, str]]) -> str:
    """Move ``[Unreleased]`` under ``[version] - date`` and add its compare link.

    Hand-written ``[Unreleased]`` entries are kept as they are. When there are none,
    the feat/fix commit subjects become the entries.
    """
    head, sep, rest = text.partition("## [Unreleased]\n")
    if not sep:
        raise ValueError("CHANGELOG.md has no '## [Unreleased]' heading")
    nxt = rest.find("\n## [")
    unreleased, tail = (rest, "") if nxt == -1 else (rest[: nxt + 1], rest[nxt + 1 :])
    body = unreleased.strip()
    if not body:
        sections = {"feat": "Added", "fix": "Fixed"}
        groups: dict[str, list[str]] = {}
        for subject, msg in commits:
            kind, _, entry = parse_commit(subject, msg)
            if kind in sections:
                groups.setdefault(sections[kind], []).append(entry[:1].upper() + entry[1:])
        body = "\n\n".join(
            f"### {title}\n\n" + "\n".join(f"- {item}" for item in groups[title])
            for title in ("Added", "Fixed")
            if title in groups
        )
    section = f"## [Unreleased]\n\n## [{version}] - {date}\n\n{body}\n\n"
    out = head + section + tail

    link = re.search(r"^\[Unreleased\]: (?P<base>\S+)/compare/(?P<prev>\S+)\.\.\.HEAD$", out, re.M)
    if link:
        base, prev = link["base"], link["prev"]
        out = out.replace(
            link[0],
            f"[Unreleased]: {base}/compare/v{version}...HEAD\n"
            f"[{version}]: {base}/compare/{prev}...v{version}",
        )
    return out


def bump_manifests(root: Path, old: str, new: str) -> None:
    """Replace every ``"version": "old"`` in the manifests with ``new``."""
    pattern = re.compile(r'("version":\s*")' + re.escape(old) + '"')
    for name in MANIFESTS:
        path = root / name
        text = path.read_text(encoding="utf-8")
        updated, count = pattern.subn(rf'\g<1>{new}"', text)
        if not count:
            raise ValueError(f'{name} has no "version": "{old}"')
        path.write_text(updated, encoding="utf-8")


def _git(*args: str) -> str:
    return subprocess.run(  # nosec B603 B607 - fixed git invocation
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout


def last_tag() -> str:
    return _git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*").strip()


def commits_since_last_tag() -> list[tuple[str, str]]:
    tag = last_tag()
    log = _git("log", "--format=%s%x00%b%x1e", f"{tag}..HEAD")
    commits = []
    for record in log.split("\x1e"):
        if record.strip():
            subject, _, body = record.strip("\n").partition("\x00")
            commits.append((subject, body))
    return commits


def project_version(root: Path = ROOT) -> str:
    with open(root / "pyproject.toml", "rb") as f:
        return str(tomllib.load(f)["project"]["version"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan and prepare the weekly release.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan")
    apply = sub.add_parser("apply")
    apply.add_argument("version")
    args = parser.parse_args(argv)

    commits = commits_since_last_tag()
    old = last_tag().removeprefix("v")
    if args.command == "plan":
        version: str | None
        if project_version() != old:
            version, reason = None, f"pyproject.toml is at {project_version()}, not v{old}"
        else:
            version, reason = next_version(old, commits)
        print(f"version={version or ''}")
        print(f"reason={reason}")
        return 0

    bump_manifests(ROOT, old, args.version)
    changelog = ROOT / "CHANGELOG.md"
    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    changelog.write_text(
        release_changelog(changelog.read_text(encoding="utf-8"), args.version, today, commits),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
