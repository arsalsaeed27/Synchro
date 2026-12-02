"""RoleChecker: the dependency that guards every route except sign-in."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Final

from fastapi import Depends

from synchro.api.deps import current_user
from synchro.domain.entities import User
from synchro.domain.enums import Role
from synchro.errors import PermissionDeniedError


class RoleChecker:
    """``Depends(RoleChecker.require(Role.ADMIN))``: 401 without a token, 403 with the wrong role."""

    @staticmethod
    def require(*roles: Role) -> Callable[..., User]:
        """A dependency that returns the caller if their role is one of ``roles``."""
        allowed = frozenset(roles)

        def check(user: Annotated[User, Depends(current_user)]) -> User:
            if user.role not in allowed:
                raise PermissionDeniedError(f"This needs one of the roles {sorted(allowed)}")
            return user

        return check


# The three access levels of the endpoint table.
_EVERYONE: Final[Any] = Depends(RoleChecker.require(*Role))
_OPERATORS: Final[Any] = Depends(RoleChecker.require(Role.ADMIN, Role.ANALYST))
_ADMINS: Final[Any] = Depends(RoleChecker.require(Role.ADMIN))

AnyRole = Annotated[User, _EVERYONE]
Operator = Annotated[User, _OPERATORS]  # ADMIN or ANALYST
Admin = Annotated[User, _ADMINS]
