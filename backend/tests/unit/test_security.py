"""Password hashing, tokens, throttling and log redaction."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from synchro.domain.enums import Role
from synchro.errors import AuthError, DomainValidationError, TooManyAttemptsError
from synchro.ids import UserId
from synchro.security.log_redaction import RedactTokens, install_redaction, redact
from synchro.security.passwords import PasswordHasher
from synchro.security.throttle import LoginThrottle
from synchro.security.tokens import TokenService

SECRET = "unit-test-secret-that-is-long-enough-for-hs256"


# ------------------------------------------------------------------------------- passwords
def test_hash_and_verify() -> None:
    hasher = PasswordHasher()
    stored = hasher.hash("correct horse")
    assert stored.startswith("$2") and "correct horse" not in stored
    assert hasher.verify("correct horse", stored)
    assert not hasher.verify("wrong horse!", stored)


def test_unknown_user_never_verifies() -> None:
    assert not PasswordHasher().verify("synchro-no-such-user", None)


@pytest.mark.parametrize("password", ["short", "x" * 73, "é" * 40])
def test_password_limits(password: str) -> None:
    with pytest.raises(DomainValidationError):
        PasswordHasher().hash(password)


def test_over_long_login_attempt_is_just_wrong() -> None:
    hasher = PasswordHasher()
    assert not hasher.verify("x" * 500, hasher.hash("x" * 72))


# ------------------------------------------------------------------------------- tokens
def tokens(**kw: object) -> TokenService:
    return TokenService(SECRET, **kw)  # type: ignore[arg-type]


def test_round_trip() -> None:
    claims = tokens().decode(tokens().issue(UserId(7), Role.ANALYST))
    assert (claims.user_id, claims.role) == (7, Role.ANALYST)
    assert claims.expires_at > datetime.now(UTC) + timedelta(minutes=59)


def test_expired_token() -> None:
    past = datetime.now(UTC) - timedelta(hours=2)
    token = tokens(clock=lambda: past).issue(UserId(1), Role.ADMIN)
    with pytest.raises(AuthError, match="expired"):
        tokens().decode(token)


@pytest.mark.parametrize(
    "token",
    [
        "not-a-token",
        jwt.encode({"sub": "1", "role": "ADMIN", "exp": 4_000_000_000}, "y" * 40, "HS256"),
        jwt.encode({"sub": "1", "role": "ADMIN"}, SECRET, "HS256"),  # no expiry
        jwt.encode({"sub": "1", "role": "ROOT", "exp": 4_000_000_000}, SECRET, "HS256"),
        jwt.encode({"sub": "abc", "role": "ADMIN", "exp": 4_000_000_000}, SECRET, "HS256"),
        jwt.encode({"sub": "1", "role": "ADMIN", "exp": 4_000_000_000}, "", "none"),
    ],
    ids=["garbage", "other-secret", "no-exp", "bad-role", "bad-sub", "alg-none"],
)
def test_bad_tokens_are_rejected(token: str) -> None:
    with pytest.raises(AuthError):
        tokens().decode(token)


# ------------------------------------------------------------------------------- throttle
class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_throttle_blocks_after_the_limit_and_recovers() -> None:
    clock = Clock()
    throttle = LoginThrottle(3, 60, clock)
    for _ in range(3):
        throttle.check("k")
        throttle.failed("k")
    with pytest.raises(TooManyAttemptsError):
        throttle.check("k")
    throttle.check("other")  # other keys are not affected
    clock.now = 61
    throttle.check("k")


def test_success_clears_the_count() -> None:
    throttle = LoginThrottle(2, 60, Clock())
    throttle.failed("k")
    throttle.succeeded("k")
    throttle.failed("k")
    throttle.check("k")


# ------------------------------------------------------------------------------- redaction
def test_tokens_are_masked() -> None:
    line = '127.0.0.1 - "WebSocket /ws/runs/1?token=eyJhbGci.abc-123_x" [accepted]'
    assert redact(line) == '127.0.0.1 - "WebSocket /ws/runs/1?token=***" [accepted]'
    assert redact(5) == 5


def test_filter_rewrites_log_arguments() -> None:
    record = logging.LogRecord(
        "uvicorn.error", logging.INFO, __file__, 1, '%s - "WebSocket %s"',
        ("c", "/ws/runs/1?token=secret.value&x=1"), None,
    )  # fmt: skip
    RedactTokens().filter(record)
    assert "secret" not in record.getMessage() and "token=***&x=1" in record.getMessage()


def test_install_is_idempotent() -> None:
    install_redaction()
    install_redaction()
    filters = logging.getLogger("uvicorn.error").filters
    assert sum(isinstance(f, RedactTokens) for f in filters) == 1
