"""Turns every error into the same JSON body: {"code": "...", "message": "..."}."""

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from src.domain.exceptions import (
    AuthenticationError,
    ConflictError,
    DomainError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    TooManyRequestsError,
)

STATUS_BY_ERROR: dict[type[DomainError], HTTPStatus] = {
    InvalidInputError: HTTPStatus.UNPROCESSABLE_ENTITY,
    AuthenticationError: HTTPStatus.UNAUTHORIZED,
    ForbiddenError: HTTPStatus.FORBIDDEN,
    NotFoundError: HTTPStatus.NOT_FOUND,
    ConflictError: HTTPStatus.CONFLICT,
    TooManyRequestsError: HTTPStatus.TOO_MANY_REQUESTS,
}


class ErrorResponse(BaseModel):
    code: str
    message: str


def error(*codes: str) -> dict[str, Any]:
    """How the documentation describes an answer: with the codes that the front end can receive."""
    return {"model": ErrorResponse, "description": ", ".join(f"`{code}`" for code in codes)}


def _response(
    status: int, code: str, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    body = ErrorResponse(code=code, message=message)
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


def _status_of(error: DomainError) -> HTTPStatus:
    # Walks up the class hierarchy, so that a subclass inherits the status of its parent.
    for cls in type(error).__mro__:
        if cls in STATUS_BY_ERROR:
            return STATUS_BY_ERROR[cls]
    return HTTPStatus.BAD_REQUEST


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def on_domain_error(_: Request, error: DomainError) -> JSONResponse:
        status = _status_of(error)
        headers = {"WWW-Authenticate": "Bearer"} if status == HTTPStatus.UNAUTHORIZED else None
        return _response(status, error.code, error.message, headers)

    @app.exception_handler(RequestValidationError)
    async def on_invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        # Never echoes the rejected value: it can be a password.
        details = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
        return _response(HTTPStatus.UNPROCESSABLE_ENTITY, "validation_error", details)

    @app.exception_handler(HTTPException)
    async def on_http_error(_: Request, error: HTTPException) -> JSONResponse:
        code = HTTPStatus(error.status_code).name.lower()
        return _response(error.status_code, code, str(error.detail), error.headers)

    @app.exception_handler(Exception)
    async def on_unexpected_error(_: Request, __: Exception) -> JSONResponse:
        # Starlette raises the exception again after this response, so the server logs it.
        return _response(
            HTTPStatus.INTERNAL_SERVER_ERROR, "internal_error", "An unexpected error occurred."
        )
