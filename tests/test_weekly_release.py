"""Tests for scripts/weekly_release.py, which plans the automatic Sunday release."""

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "weekly_release.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("weekly_release", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wr = _load()


class TestNextVersion:
    @pytest.mark.parametrize(
        ("subjects", "expected"),
        [
            (["fix: redact CDP URLs (#86)"], "0.5.2"),
            (["fix(ci): pin actions", "chore: bump deps"], "0.5.2"),
            (["feat: add --install-browser (#83)", "fix: x"], "0.6.0"),
            (["feat(tools): new tool"], "0.6.0"),
        ],
    )
    def test_feat_is_minor_and_fix_is_patch(self, subjects: list[str], expected: str) -> None:
        version, _ = wr.next_version("0.5.1", [(s, "") for s in subjects])
        assert version == expected

    @pytest.mark.parametrize(
        "subjects",
        [
            [],
            ["chore: release 0.5.1 (#87)", "ci: pin actions", "docs: typo"],
            ["Merge pull request #84 from x/dependabot/npm", "chore(deps): bump filelock"],
        ],
    )
    def test_nothing_to_release(self, subjects: list[str]) -> None:
        version, reason = wr.next_version("0.5.1", [(s, "") for s in subjects])
        assert version is None
        assert "no feat: or fix:" in reason

    @pytest.mark.parametrize(
        "commit",
        [("feat!: drop python 3.11", ""), ("fix: x", "body\n\nBREAKING CHANGE: removed y")],
    )
    def test_breaking_change_is_left_for_a_manual_release(self, commit: tuple[str, str]) -> None:
        version, reason = wr.next_version("0.5.1", [commit, ("fix: other", "")])
        assert version is None
        assert "by hand" in reason


CHANGELOG = """# Changelog

## [Unreleased]
{unreleased}
## [0.5.1] - 2026-12-08

### Security

- Old entry.

[Unreleased]: https://github.com/o/r/compare/v0.5.1...HEAD
[0.5.1]: https://github.com/o/r/compare/v0.5.0...v0.5.1
"""


class TestReleaseChangelog:
    def test_hand_written_entries_are_kept(self) -> None:
        text = CHANGELOG.format(unreleased="\n### Fixed\n\n- Written by hand.\n")
        out = wr.release_changelog(text, "0.5.2", "2026-12-13", [("fix: from git", "")])

        assert (
            "## [Unreleased]\n\n## [0.5.2] - 2026-12-13\n\n### Fixed\n\n- Written by hand.\n" in out
        )
        assert "from git" not in out
        assert "## [0.5.1] - 2026-12-08" in out

    def test_empty_unreleased_is_filled_from_commits(self) -> None:
        text = CHANGELOG.format(unreleased="\n")
        commits = [("feat: add a tool (#90)", ""), ("fix(ci): flaky (#91)", ""), ("chore: x", "")]
        out = wr.release_changelog(text, "0.6.0", "2026-12-13", commits)

        assert (
            "## [0.6.0] - 2026-12-13\n\n### Added\n\n- Add a tool (#90)\n\n"
            "### Fixed\n\n- Flaky (#91)\n\n## [0.5.1]"
        ) in out
        assert "chore" not in out

    def test_compare_links_are_updated(self) -> None:
        out = wr.release_changelog(CHANGELOG.format(unreleased="\n"), "0.5.2", "d", [])

        assert "[Unreleased]: https://github.com/o/r/compare/v0.5.2...HEAD\n" in out
        assert "[0.5.2]: https://github.com/o/r/compare/v0.5.1...v0.5.2\n" in out
        assert "[0.5.1]: https://github.com/o/r/compare/v0.5.0...v0.5.1" in out

    def test_missing_heading_fails(self) -> None:
        with pytest.raises(ValueError, match="Unreleased"):
            wr.release_changelog("# Changelog\n", "0.5.2", "d", [])


class TestBumpManifests:
    def test_every_real_manifest_carries_the_current_version(self, tmp_path: Path) -> None:
        current = wr.project_version(ROOT)
        for name in wr.MANIFESTS:
            target = tmp_path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text((ROOT / name).read_text(encoding="utf-8"), encoding="utf-8")

        wr.bump_manifests(tmp_path, current, "9.9.9")

        server = json.loads((tmp_path / "server.json").read_text(encoding="utf-8"))
        assert server["version"] == "9.9.9"
        assert all(p["version"] == "9.9.9" for p in server["packages"])
        stale = re.compile(r'"version":\s*"' + re.escape(current) + '"')
        for name in wr.MANIFESTS:
            assert not stale.search((tmp_path / name).read_text(encoding="utf-8")), name

    def test_the_firefox_extension_manifest_is_bumped(self) -> None:
        # tests/test_version.py checks it against pyproject.toml, so every release bumps it.
        assert "extension/firefox/addon/manifest.json" in wr.MANIFESTS

    def test_a_manifest_without_the_old_version_fails(self, tmp_path: Path) -> None:
        for name in wr.MANIFESTS:
            target = tmp_path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('{"version": "1.0.0"}', encoding="utf-8")
        with pytest.raises(ValueError, match=r"plugin\.json"):
            wr.bump_manifests(tmp_path, "0.5.1", "0.5.2")
