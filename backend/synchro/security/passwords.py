"""PasswordHasher: bcrypt through pwdlib. Plain passwords are never stored or logged."""

from __future__ import annotations

from typing import Final

from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

from synchro.errors import DomainValidationError

DEFAULT_ROUNDS: Final = 12  # bcrypt work factor: about a quarter of a second per hash
MIN_PASSWORD_CHARS: Final = 8
MAX_PASSWORD_BYTES: Final = 72  # bcrypt reads no further; the library refuses longer input


def _too_long(password: str) -> bool:
    return len(password.encode("utf-8")) > MAX_PASSWORD_BYTES


class PasswordHasher:
    """Hashes new passwords and checks login attempts."""

    def __init__(self, rounds: int = DEFAULT_ROUNDS) -> None:
        self._hasher = PasswordHash((BcryptHasher(rounds=rounds),))
        # compared against when the user does not exist, so both cases take the same time
        self._dummy_hash = self._hasher.hash("synchro-no-such-user")

    def hash(self, password: str) -> str:
        """Bcrypt hash of a new password (8 characters to 72 bytes)."""
        if len(password) < MIN_PASSWORD_CHARS or _too_long(password):
            raise DomainValidationError(
                f"Password must be at least {MIN_PASSWORD_CHARS} characters and at most "
                f"{MAX_PASSWORD_BYTES} bytes"
            )
        return self._hasher.hash(password)

    def verify(self, password: str, password_hash: str | None) -> bool:
        """Whether ``password`` matches; ``None`` means "no such user" and is always False.

        SC: type compatibility — ``str | None`` forces every caller to face the missing-user case
        (mypy rejects passing Optional where str is required); Java would need an Optional.
        """
        if _too_long(password):
            return False  # no stored password can be that long
        matches = self._hasher.verify(password, password_hash or self._dummy_hash)
        return matches and password_hash is not None
