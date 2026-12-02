"""The one place that turns exceptions into HTTP responses (ARCHITECTURE.md §5)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, Final

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from synchro.errors import (
    AuthError,
    CapacityExceededError,
    ConflictError,
    DomainValidationError,
    NotFoundError,
    PermissionDeniedError,
    SimulationError,
    SynchroError,
)

log = logging.getLogger(__name__)

# SC: exception hierarchy and mapping — one entry per BRANCH of the hierarchy; a subclass inherits
# its parent's status because the lookup walks the exception's method resolution order
# (Java: @ExceptionHandler for a superclass catches its subclasses).
STATUS_BY_ERROR: Final[Mapping[type[SynchroError], int]] = {
    DomainValidationError: 422,
    NotFoundError: 404,
    ConflictError: 409,
    CapacityExceededError: 429,
    AuthError: 401,
    PermissionDeniedError: 403,
    SimulationError: 500,
    SynchroError: 500,
}


def status_of(error: SynchroError) -> int:
    """HTTP status of a SYNCHRO error: that of its nearest mapped ancestor."""
    for cls in type(error).__mro__:
        if cls in STATUS_BY_ERROR:
            return STATUS_BY_ERROR[cls]
    return 500


def _response(status: int, body: Mapping[str, Any]) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(dict(body), status_code=status, headers=headers)


async def _synchro_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, SynchroError)  # registered for this class only
    status = status_of(exc)
    body = exc.to_body()
    if status >= 500:  # internal details (paths, SUMO output) go to the log, not to the client
        log.error("%s %s failed", request.method, request.url.path, exc_info=exc)
        body["message"] = "The server could not complete the request"
    return _response(status, body)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # only location and message: echoing the input could repeat a password back
    details = [
        {"loc": [str(part) for part in e["loc"]], "msg": str(e["msg"])} for e in exc.errors()
    ]
    message = "; ".join(f"{'.'.join(d['loc'][1:]) or d['loc'][0]}: {d['msg']}" for d in details)
    return _response(
        422, {"error": "DomainValidationError", "message": message, "details": details}
    )


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    name = {404: "NotFoundError", 405: "MethodNotAllowed"}.get(exc.status_code, "HttpError")
    return _response(exc.status_code, {"error": name, "message": str(exc.detail)})


async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled error in %s %s", request.method, request.url.path, exc_info=exc)
    return _response(500, {"error": "InternalError", "message": "Internal server error"})


def register_error_handlers(app: FastAPI) -> None:
    """Install the handlers."""
    app.add_exception_handler(SynchroError, _synchro_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected)
