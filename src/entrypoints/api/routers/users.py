from fastapi import APIRouter

from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.auth import ChangePasswordRequest, TokensResponse

router = APIRouter(prefix="/users", tags=["users"])


@router.put(
    "/me/password", summary="Change your password", responses={401: {"model": ErrorResponse}}
)
async def change_password(
    body: ChangePasswordRequest, user: CurrentUser, services: Services
) -> TokensResponse:
    """Logs out your other devices, and returns new tokens for this one."""
    tokens = await services.auth.change_password(
        user.id, body.current_password.get_secret_value(), body.new_password.get_secret_value()
    )
    return TokensResponse.of(tokens)
