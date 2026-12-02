"""TokenService: signed, expiring JWT access tokens (HS256)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from synchro.domain.enums import Role
from synchro.errors import AuthError
from synchro.ids import UserId


@dataclass(frozen=True, slots=True)
class TokenClaims:
    """What a verified token says."""

    user_id: UserId
    role: Role
    expires_at: datetime


def _utc_now() -> datetime:
    return datetime.now(UTC)


class TokenService:
    """Issues and verifies access tokens with one secret."""

    def __init__(
        self,
        secret: str,
        *,
        algorithm: str = "HS256",
        expire_minutes: int = 60,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self.expires_in = timedelta(minutes=expire_minutes)
        self._clock = clock

    def issue(self, user_id: UserId, role: Role) -> str:
        """A token for this user, valid for ``expires_in``."""
        now = self._clock()
        payload = {
            "sub": str(user_id),
            "role": role.value,
            "iat": now,
            "exp": now + self.expires_in,
        }
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    def decode(self, token: str) -> TokenClaims:
        """Verify signature and expiry; AuthError (401) for anything else."""
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[self._algorithm],  # never trust the token's own "alg" header
                options={"require": ["exp", "sub"]},
            )
            # SC: type conversion — the token carries strings; each is converted explicitly and
            # a value that cannot be converted rejects the token.
            return TokenClaims(
                user_id=UserId(int(payload["sub"])),
                role=Role(payload["role"]),
                expires_at=datetime.fromtimestamp(payload["exp"], UTC),
            )
        except jwt.ExpiredSignatureError as e:
            raise AuthError("Your session has expired; sign in again") from e
        except (jwt.InvalidTokenError, KeyError, ValueError, TypeError) as e:
            raise AuthError("Invalid access token") from e
