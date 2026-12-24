from http import HTTPStatus
from urllib.parse import parse_qsl

from fastapi import APIRouter, Request

from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.auth import (
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    TokensResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    summary="Create an account and log in",
    status_code=HTTPStatus.CREATED,
    responses={409: {"model": ErrorResponse}},
)
async def register(body: RegisterRequest, services: Services) -> TokensResponse:
    tokens = await services.auth.register(
        body.email, body.username, body.password.get_secret_value()
    )
    return TokensResponse.of(tokens)


@router.post("/login", summary="Log in", responses={401: {"model": ErrorResponse}})
async def login(body: LoginRequest, services: Services) -> TokensResponse:
    tokens = await services.auth.login(body.email, body.password.get_secret_value())
    return TokensResponse.of(tokens)


@router.post("/token", include_in_schema=False)
async def log_in_from_swagger(request: Request, services: Services) -> TokensResponse:
    """The Authorize button sends a form, whose `username` field holds the e-mail address."""
    form = dict(parse_qsl((await request.body()).decode(errors="replace")))
    tokens = await services.auth.login(form.get("username", ""), form.get("password", ""))
    return TokensResponse.of(tokens)


@router.post(
    "/refresh",
    summary="Exchange a refresh token for new tokens",
    responses={401: {"model": ErrorResponse}},
)
async def refresh(body: RefreshTokenRequest, services: Services) -> TokensResponse:
    """The one you send stops working. If it is sent twice at the same time, only one succeeds."""
    tokens = await services.auth.refresh(body.refresh_token.get_secret_value())
    return TokensResponse.of(tokens)


@router.post(
    "/logout",
    summary="End the session of a refresh token",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: {"model": ErrorResponse}},
)
async def logout(body: RefreshTokenRequest, _: CurrentUser, services: Services) -> None:
    await services.auth.logout(body.refresh_token.get_secret_value())
