"""POST /auth/login, GET /auth/me."""

from __future__ import annotations

from fastapi import APIRouter, Request

from synchro.api import schemas
from synchro.api.deps import Auth
from synchro.api.presenters import errors
from synchro.security.role_checker import AnyRole

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", responses=errors(401, 422, 429), summary="Sign in")
def login(body: schemas.LoginRequest, request: Request, auth: Auth) -> schemas.TokenResponse:
    """Exchange a username and password for a bearer token.

    401 has the same message for an unknown user and a wrong password. 429 after repeated failures
    from one client for one username.
    """
    client = request.client.host if request.client else "unknown"
    result = auth.authenticate(body.username, body.password, client)
    return schemas.TokenResponse(
        access_token=result.access_token,
        expires_in=result.expires_in_sec,
        user=schemas.UserOut.model_validate(result.user),
    )


@router.get("/me", responses=errors(401), summary="The signed-in user")
def me(user: AnyRole) -> schemas.UserOut:
    """Who the token belongs to."""
    return schemas.UserOut.model_validate(user)
