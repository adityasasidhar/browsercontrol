"""Pairing with the Firefox extension: a one-time code, then a long-lived secret.

The first connection shows a short code in the connect tool's result; the user
types it into the extension's popup. The server then issues a secret, which the
extension keeps and presents on every later connection. The secret is stored in
a private file so it survives server restarts.
"""

import hmac
import json
import os
import secrets
import time
from collections.abc import Callable
from pathlib import Path

# How long a pairing code stays valid, in seconds.
PAIRING_CODE_TTL_S = 120


def format_code(code: str) -> str:
    """Show a six-digit code as two groups ("123456" -> "123-456")."""
    return f"{code[:3]}-{code[3:]}"


class Pairing:
    """The pairing code in progress and the stored secret of the paired extension."""

    def __init__(self, path: Path, clock: Callable[[], float] = time.monotonic) -> None:
        self._path = path
        self._clock = clock
        self._code: str | None = None
        self._code_expires = 0.0

    @property
    def is_paired(self) -> bool:
        return self._secret() is not None

    def new_code(self) -> str:
        """Start pairing: a fresh six-digit code, replacing any earlier one."""
        self._code = f"{secrets.randbelow(10**6):06d}"
        self._code_expires = self._clock() + PAIRING_CODE_TTL_S
        return self._code

    def accept_code(self, code: str) -> str | None:
        """Pair with a code: the new secret (now stored), or None for a wrong or expired code."""
        expected = self._code
        if expected is None or self._clock() > self._code_expires:
            return None
        if not hmac.compare_digest(code.encode(), expected.encode()):
            return None
        self._code = None
        secret = secrets.token_urlsafe(32)
        self._store(secret)
        return secret

    def accept_secret(self, secret: str) -> bool:
        stored = self._secret()
        return stored is not None and hmac.compare_digest(secret.encode(), stored.encode())

    def forget(self) -> None:
        self._path.unlink(missing_ok=True)

    def _secret(self) -> str | None:
        try:
            value = json.loads(self._path.read_text("utf-8")).get("secret")
        except (OSError, ValueError, AttributeError):
            return None
        return value if isinstance(value, str) and value else None

    def _store(self, secret: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.unlink(missing_ok=True)
        # Created private from the start: the secret never sits in a readable file.
        fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"secret": secret}, f)
