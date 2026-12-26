from http import HTTPStatus
from urllib.parse import parse_qsl

from fastapi import APIRouter, BackgroundTasks, Request

from src.domain.model.email_link import LinkPurpose
from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import ErrorResponse, error
from src.entrypoints.api.schemas.auth import (
    ForgottenPasswordRequest,
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokensResponse,
    VerifyEmailRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    summary="Create an account and log in",
    status_code=HTTPStatus.CREATED,
    responses={409: {"model": ErrorResponse}},
)
async def register(
    body: RegisterRequest, services: Services, background: BackgroundTasks
) -> TokensResponse:
    """Also sends a link to confirm the address. The account works without waiting for it."""
    tokens = await services.auth.register(
        body.email, body.username, body.password.get_secret_value()
    )
    background.add_task(
        services.email_links.send_link,
        body.email,
        LinkPurpose.EMAIL_VERIFICATION,
        body.language,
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


@router.post(
    "/forgotten-password",
    summary="Receive a link to choose a new password",
    status_code=HTTPStatus.NO_CONTENT,
    responses={
        422: error("invalid_email", "validation_error"),
        429: error("email_quota_reached"),
    },
)
async def request_password_link(
    body: ForgottenPasswordRequest, services: Services, background: BackgroundTasks
) -> None:
    """The answer is the same whether the address has an account or not.

    The link works once, for one hour. An account receives 3 links an hour and 5 a day at most.
    """
    await services.email_links.check_request(body.email)
    # After the answer: its delay must not reveal who has an account.
    background.add_task(
        services.email_links.send_link, body.email, LinkPurpose.PASSWORD_RESET, body.language
    )


@router.post(
    "/reset-password",
    summary="Choose a new password with the link",
    status_code=HTTPStatus.NO_CONTENT,
    responses={422: error("invalid_link", "invalid_password", "validation_error")},
)
async def reset_password(
    body: ResetPasswordRequest, services: Services, background: BackgroundTasks
) -> None:
    """Logs out every device: log in again with the new password."""
    user = await services.email_links.reset_password(
        body.token.get_secret_value(), body.new_password.get_secret_value()
    )
    background.add_task(services.email_links.announce_new_password, user, body.language)


@router.post(
    "/verify-email",
    summary="Confirm your e-mail address with the link",
    status_code=HTTPStatus.NO_CONTENT,
    responses={422: error("invalid_link", "validation_error")},
)
async def verify_email(body: VerifyEmailRequest, services: Services) -> None:
    """Works without logging in, because the link can be opened on another device."""
    await services.email_links.verify_email(body.token.get_secret_value())
