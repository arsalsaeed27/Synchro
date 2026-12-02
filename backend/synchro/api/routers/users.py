"""User administration (ADMIN only)."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from synchro.api import schemas
from synchro.api.deps import Users
from synchro.api.presenters import Limit, Offset, errors
from synchro.security.role_checker import Admin

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", responses=errors(401, 403, 422), summary="List users")
def list_users(
    _: Admin, users: Users, limit: Limit = 50, offset: Offset = 0
) -> schemas.Page[schemas.UserOut]:
    """One page of accounts."""
    page, total = users.list(limit, offset)
    items = [schemas.UserOut.model_validate(u) for u in page]
    return schemas.Page(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=errors(401, 403, 409, 422),
    summary="Create a user",
)
def create_user(body: schemas.UserCreate, _: Admin, users: Users) -> schemas.UserOut:
    """409 if the username is taken."""
    return schemas.UserOut.model_validate(users.create(body.username, body.password, body.role))


@router.patch(
    "/{user_id}/role", responses=errors(401, 403, 404, 409, 422), summary="Change a user's role"
)
def change_role(user_id: int, body: schemas.RoleUpdate, _: Admin, users: Users) -> schemas.UserOut:
    """409 if this would leave no administrator."""
    return schemas.UserOut.model_validate(users.assign_role(user_id, body.role))


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404, 409),
    summary="Delete a user",
)
def delete_user(user_id: int, _: Admin, users: Users) -> Response:
    """409 if this is the last administrator. Their scenarios and runs are kept."""
    users.delete(user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
