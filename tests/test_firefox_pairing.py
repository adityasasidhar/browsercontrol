"""Pairing BrowserControl with the Firefox extension: one-time codes and the stored secret."""

import stat
import sys
from pathlib import Path

import pytest

from browsercontrol.firefox.pairing import (
    MAX_CODE_ATTEMPTS,
    PAIRING_CODE_TTL_S,
    Pairing,
    format_code,
    make_proof,
)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _holds(pairing: Pairing, secret: str) -> bool:
    """Whether ``pairing`` recognises a proof made with ``secret``."""
    return pairing.check_proof("extension", "nonce", make_proof(secret, "extension", "nonce"))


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


def test_code_is_discarded_after_too_many_wrong_tries(tmp_path: Path) -> None:
    # A local program could otherwise try all million codes within the two minutes.
    pairing = Pairing(tmp_path / "pairing.json")
    code = pairing.new_code()
    wrong = [f"{n:06d}" for n in range(MAX_CODE_ATTEMPTS + 1) if f"{n:06d}" != code]
    for guess in wrong[:MAX_CODE_ATTEMPTS]:
        assert pairing.accept_code(guess) is None
    assert pairing.accept_code(code) is None
    assert not pairing.is_paired
    assert MAX_CODE_ATTEMPTS <= 5


def test_a_new_code_resets_the_tries(tmp_path: Path) -> None:
    pairing = Pairing(tmp_path / "pairing.json")
    first = pairing.new_code()
    for _ in range(MAX_CODE_ATTEMPTS - 1):
        assert pairing.accept_code("x") is None
    code = pairing.new_code()
    for _ in range(MAX_CODE_ATTEMPTS - 1):
        assert pairing.accept_code("x") is None
    assert first and pairing.accept_code(code)


def test_secret_is_persisted_and_accepted_later(tmp_path: Path) -> None:
    path = tmp_path / "pairing.json"
    pairing = Pairing(path)
    secret = pairing.accept_code(pairing.new_code())
    assert secret is not None
    later = Pairing(path)
    assert later.is_paired and _holds(later, secret)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_secret_file_is_private(tmp_path: Path) -> None:
    path = tmp_path / "pairing.json"
    pairing = Pairing(path)
    pairing.accept_code(pairing.new_code())
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_wrong_secret_is_refused(tmp_path: Path) -> None:
    pairing = Pairing(tmp_path / "pairing.json")
    pairing.accept_code(pairing.new_code())
    assert not _holds(pairing, "nope")


def test_unpaired_refuses_any_secret(tmp_path: Path) -> None:
    assert not _holds(Pairing(tmp_path / "pairing.json"), "")


def test_forget_removes_the_secret(tmp_path: Path) -> None:
    path = tmp_path / "pairing.json"
    pairing = Pairing(path)
    secret = pairing.accept_code(pairing.new_code())
    pairing.forget()
    assert not pairing.is_paired and not path.exists()
    assert not _holds(Pairing(path), secret or "")


def test_format_code() -> None:
    assert format_code("123456") == "123-456"


def test_proof_is_an_hmac_of_label_and_nonce(tmp_path: Path) -> None:
    # The same vector is checked in extension/firefox/tests/connection.test.js.
    path = tmp_path / "pairing.json"
    path.write_text('{"secret": "s3cret"}', encoding="utf-8")
    pairing = Pairing(path)
    assert (
        pairing.proof("server", "ext-nonce-0123456789")
        == "C11zgKqoJddqD71bYtL2dNOtQFYQgqTw5ux2NsnAuEg"
    )
    assert pairing.check_proof(
        "extension", "srv-nonce-0123456789", "k-fs0Lhwfc6NFNkOdH31T9Sze0IZ6eDjbZyVCYY2KIw"
    )
    assert not pairing.check_proof("extension", "srv-nonce-0123456789", "wrong")


def test_unpaired_has_no_proof(tmp_path: Path) -> None:
    pairing = Pairing(tmp_path / "pairing.json")
    assert pairing.proof("server", "n" * 20) is None
    assert not pairing.check_proof("extension", "n" * 20, "anything")
