"""Pairing BrowserControl with the Firefox extension: one-time codes and the stored secret."""

import stat
import sys
from pathlib import Path

import pytest

from browsercontrol.firefox.pairing import PAIRING_CODE_TTL_S, Pairing, format_code


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_code_is_six_digits(tmp_path: Path) -> None:
    code = Pairing(tmp_path / "pairing.json").new_code()
    assert len(code) == 6 and code.isdigit()


def test_code_expires_after_ttl(tmp_path: Path) -> None:
    clock = Clock()
    pairing = Pairing(tmp_path / "pairing.json", clock=clock)
    code = pairing.new_code()
    clock.now += PAIRING_CODE_TTL_S + 1
    assert pairing.accept_code(code) is None
    assert not pairing.is_paired


def test_code_is_single_use(tmp_path: Path) -> None:
    pairing = Pairing(tmp_path / "pairing.json")
    code = pairing.new_code()
    assert pairing.accept_code(code)
    assert pairing.accept_code(code) is None


def test_wrong_code_is_refused(tmp_path: Path) -> None:
    pairing = Pairing(tmp_path / "pairing.json")
    code = pairing.new_code()
    wrong = "000000" if code != "000000" else "111111"
    assert pairing.accept_code(wrong) is None


def test_secret_is_persisted_and_accepted_later(tmp_path: Path) -> None:
    path = tmp_path / "pairing.json"
    pairing = Pairing(path)
    secret = pairing.accept_code(pairing.new_code())
    assert secret is not None
    later = Pairing(path)
    assert later.is_paired and later.accept_secret(secret)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_secret_file_is_private(tmp_path: Path) -> None:
    path = tmp_path / "pairing.json"
    pairing = Pairing(path)
    pairing.accept_code(pairing.new_code())
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_wrong_secret_is_refused(tmp_path: Path) -> None:
    pairing = Pairing(tmp_path / "pairing.json")
    pairing.accept_code(pairing.new_code())
    assert not pairing.accept_secret("nope")


def test_unpaired_refuses_any_secret(tmp_path: Path) -> None:
    assert not Pairing(tmp_path / "pairing.json").accept_secret("")


def test_forget_removes_the_secret(tmp_path: Path) -> None:
    path = tmp_path / "pairing.json"
    pairing = Pairing(path)
    secret = pairing.accept_code(pairing.new_code())
    pairing.forget()
    assert not pairing.is_paired and not path.exists()
    assert not Pairing(path).accept_secret(secret or "")


def test_format_code() -> None:
    assert format_code("123456") == "123-456"
