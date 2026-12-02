"""AuthService: sign-in and "who is calling"."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final

from synchro.domain.entities import User
from synchro.errors import AuthError
from synchro.ids import UserId
from synchro.repositories.entity_repositories import UserRepository
from synchro.security.passwords import PasswordHasher
from synchro.security.throttle import LoginThrottle
from synchro.security.tokens import TokenService

log = logging.getLogger(__name__)

# one message for an unknown user and a wrong password: the response must not reveal which
LOGIN_FAILED: Final = "Incorrect username or password"


@dataclass(frozen=True, slots=True)
class LoginResult:
    """A signed-in user and their token."""

    access_token: str
    expires_in_sec: int
    user: User


class AuthService:
    """Authentication against the users table."""

    def __init__(
        self,
        users: UserRepository,
        hasher: PasswordHasher,
        tokens: TokenService,
        throttle: LoginThrottle,
    ) -> None:
        self._users = users
        self._hasher = hasher
        self._tokens = tokens
        self._throttle = throttle

    def authenticate(self, username: str, password: str, client: str) -> LoginResult:
        """Check the credentials and issue a token (AuthError / TooManyAttemptsError)."""
        key = (client, username.casefold())
        self._throttle.check(key)
        user = self._users.find_by_username(username)
        # verify() runs a bcrypt comparison even for unknown users, so timing does not differ
        if not self._hasher.verify(password, user.password_hash if user else None) or not user:
            self._throttle.failed(key)
            log.warning("failed login from %s", client)  # never the password, not even the name
            raise AuthError(LOGIN_FAILED)
        self._throttle.succeeded(key)
        token = self._tokens.issue(UserId(user.id), user.role)
        return LoginResult(token, int(self._tokens.expires_in.total_seconds()), user)

    def user_for_token(self, token: str) -> User:
        """The user a valid token belongs to.

        The role is read from the database, not from the token, so a role change or a deleted
        account takes effect at once rather than when the token expires.
        """
        claims = self._tokens.decode(token)
        user = self._users.get(claims.user_id)
        if user is None:
            raise AuthError("This account no longer exists")
        return user
