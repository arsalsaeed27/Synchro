"""UserService: account administration."""

from __future__ import annotations

from collections.abc import Sequence

from synchro.domain.entities import User
from synchro.domain.enums import Role
from synchro.errors import ConflictError, UsernameTakenError
from synchro.repositories.entity_repositories import UserRepository
from synchro.security.passwords import PasswordHasher


class UserService:
    """Create, list, re-role and delete users."""

    def __init__(self, users: UserRepository, hasher: PasswordHasher) -> None:
        self._users = users
        self._hasher = hasher

    def list(self, limit: int, offset: int) -> tuple[Sequence[User], int]:
        """One page of users and the total count."""
        return self._users.list(limit=limit, offset=offset), self._users.count()

    def create(self, username: str, password: str, role: Role) -> User:
        """A new account (UsernameTakenError if the name exists)."""
        if self._users.find_by_username(username) is not None:
            raise UsernameTakenError(f"Username {username!r} is already taken")
        return self._users.add(
            User(username=username, password_hash=self._hasher.hash(password), role=role)
        )

    def assign_role(self, user_id: int, role: Role) -> User:
        """Change a user's role."""
        user = self._users.require(user_id)
        if role is not Role.ADMIN:
            self._keep_an_admin(user)
        user.role = role
        return user

    def delete(self, user_id: int) -> None:
        """Remove an account; what the user created stays."""
        self._keep_an_admin(self._users.require(user_id))
        self._users.delete(user_id)

    def _keep_an_admin(self, leaving: User) -> None:
        if leaving.role is Role.ADMIN and self._users.count_role(Role.ADMIN) <= 1:
            raise ConflictError("This is the only administrator; create another one first")
