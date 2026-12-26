"""Tests for environment-driven configuration."""

from pathlib import Path

import pytest

from browsercontrol.config import Config, redact_url


@pytest.mark.parametrize(
    ("value", "engine"),
    [("", "chromium"), (" Firefox ", "firefox"), ("unsupported", "chromium")],
)
def test_browser_engine_from_env(monkeypatch: pytest.MonkeyPatch, value: str, engine: str) -> None:
    monkeypatch.setenv("BROWSER_ENGINE", value)
    assert Config.from_env().engine == engine


class TestPathConfig:
    """Path settings resolved from the environment."""

    def test_recordings_and_snapshots_follow_the_profile_by_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Unset, both sit beside the profile dir — not beside the default home dir."""
        monkeypatch.delenv("BROWSER_RECORDINGS_DIR", raising=False)
        monkeypatch.delenv("BROWSER_SNAPSHOTS_DIR", raising=False)
        monkeypatch.setenv("BROWSER_USER_DATA_DIR", "/custom/place/profile")

        config = Config.from_env()

        assert config.recordings_dir == Path("/custom/place/recordings")
        assert config.snapshots_dir == Path("/custom/place/snapshots")

    def test_recordings_and_snapshots_are_overridable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("BROWSER_RECORDINGS_DIR", "/traces")
        monkeypatch.setenv("BROWSER_SNAPSHOTS_DIR", "/shots")

        config = Config.from_env()

        assert config.recordings_dir == Path("/traces")
        assert config.snapshots_dir == Path("/shots")

    def test_executable_path_defaults_to_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Unset means 'let Playwright pick its bundled build'."""
        monkeypatch.delenv("BROWSER_EXECUTABLE_PATH", raising=False)

        assert Config.from_env().executable_path is None

    def test_executable_path_is_read_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("BROWSER_EXECUTABLE_PATH", "/usr/bin/google-chrome")

        assert Config.from_env().executable_path == Path("/usr/bin/google-chrome")


class TestRedactUrl:
    """CDP URLs often carry an API key; redact_url keeps it out of logs and results."""

    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("http://localhost:9222", "http://localhost:9222"),
            ("wss://cdp.example.com/session/1", "wss://cdp.example.com/session/1"),
            (
                "wss://cdp.example.com/?token=sk-secret&region=us",
                "wss://cdp.example.com/?token=***&region=***",
            ),
            ("wss://cdp.example.com/?sk-secret", "wss://cdp.example.com/?***"),
            ("wss://user:sk-secret@cdp.example.com:443/x", "wss://***@cdp.example.com:443/x"),
            ("wss://cdp.example.com/#sk-secret", "wss://cdp.example.com/#***"),
        ],
    )
    def test_masks_credentials(self, url: str, expected: str) -> None:
        assert redact_url(url) == expected

    def test_unparseable_url_is_not_echoed(self) -> None:
        assert "sk-secret" not in redact_url("http://[sk-secret")


def test_firefox_port_defaults_to_9233(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BROWSER_FIREFOX_PORT", raising=False)
    assert Config.from_env().firefox_port == 9233


def test_firefox_port_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BROWSER_FIREFOX_PORT", "9300")
    assert Config.from_env().firefox_port == 9300


def test_firefox_pairing_file_default() -> None:
    assert Config().firefox_pairing_file.name == "firefox-pairing.json"


@pytest.mark.parametrize("name", ["HEADLESS", "ISOLATE_CLIENTS", "ALLOW_UNSAFE_SCHEMES"])
@pytest.mark.parametrize("value", ["true", "1", "YES", " on ", "false", "0", "No", "off", ""])
def test_switches_accept_the_usual_spellings(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(f"BROWSER_{name}", value)
    expected = value.strip().lower() in ("true", "1", "yes", "on")
    assert getattr(Config.from_env(), name.lower()) is expected


def test_unknown_switch_value_warns_and_keeps_the_default(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("BROWSER_HEADLESS", "hidden")
    assert Config.from_env().headless is False
    assert "Ignoring BROWSER_HEADLESS='hidden'" in caplog.text


@pytest.mark.parametrize(
    ("name", "field"),
    [
        ("BROWSER_VIEWPORT_WIDTH", "viewport_width"),
        ("BROWSER_VIEWPORT_HEIGHT", "viewport_height"),
        ("BROWSER_TIMEOUT", "timeout_ms"),
        ("BROWSER_SETTLE_TIMEOUT", "settle_timeout_ms"),
        ("BROWSER_FIREFOX_PORT", "firefox_port"),
        ("BROWSER_PORT", "port"),
        ("BROWSER_IMAGE_QUALITY", "image_quality"),
        ("BROWSER_IMAGE_MAX_WIDTH", "image_max_width"),
    ],
)
def test_numbers_are_read_and_a_bad_one_warns_instead_of_stopping_the_server(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str, field: str
) -> None:
    monkeypatch.setenv(name, " 77 ")
    assert getattr(Config.from_env(), field) == 77
    monkeypatch.setenv(name, "1280px")
    assert getattr(Config.from_env(), field) == getattr(Config(), field)
    assert f"Ignoring {name}='1280px'" in caplog.text
