from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from src.entrypoints.api.deps import Admin, CurrentUser, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.auth import ChangePasswordRequest, TokensResponse
from src.entrypoints.api.schemas.image import ImageResponse
from src.entrypoints.api.schemas.user import (
    EditProfileRequest,
    MyProfile,
    PublicProfile,
    UsersPage,
    UserSummary,
)
from src.entrypoints.api.uploads import IMAGE_BODY, UploadedImage

router = APIRouter(prefix="/users", tags=["users"])
ERROR = {"model": ErrorResponse}


@router.get("", summary="Browse the users")
async def browse_users(
    services: Services,
    limit: Annotated[int, Query(ge=1, le=100, description="Number of users to return")] = 20,
    # PostgreSQL refuses the numbers it cannot store: without a maximum, they would be an error 500.
    offset: Annotated[int, Query(ge=0, le=1_000_000, description="Number of users to skip")] = 0,
) -> UsersPage:
    """Sorted by username."""
    page = await services.users.browse(limit, offset)
    return UsersPage(
        items=[UserSummary.of(user, services.images) for user in page.items], total=page.total
    )


# The routes under /me come before /{user_id}, which would take "me" for an identifier.


@router.get("/me", summary="Read your own profile", responses={401: ERROR})
async def read_my_profile(user: CurrentUser, services: Services) -> MyProfile:
    """Contains what only you can see, such as your e-mail address."""
    return MyProfile.of(user, services.images)


@router.patch("/me", summary="Edit your profile", responses={401: ERROR, 409: ERROR})
async def edit_my_profile(
    body: EditProfileRequest, user: CurrentUser, services: Services
) -> MyProfile:
    """Only changes the fields you send."""
    changed = await services.users.update(user.id, **body.model_dump())
    return MyProfile.of(changed, services.images)


@router.delete(
    "/me",
    summary="Delete your account",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ERROR},
)
async def delete_my_account(user: CurrentUser, services: Services) -> None:
    """Also deletes everything you added, images included. This cannot be undone."""
    await services.users.delete(user.id)


@router.put("/me/password", summary="Change your password", responses={401: ERROR})
async def change_password(
    body: ChangePasswordRequest, user: CurrentUser, services: Services
) -> TokensResponse:
    """Logs out your other devices, and returns new tokens for this one."""
    tokens = await services.auth.change_password(
        user.id, body.current_password.get_secret_value(), body.new_password.get_secret_value()
    )
    return TokensResponse.of(tokens)


@router.put(
    "/me/avatar",
    summary="Replace your avatar",
    openapi_extra=IMAGE_BODY,
    responses={401: ERROR},
)
async def replace_avatar(
    user: CurrentUser, image: UploadedImage, services: Services
) -> ImageResponse:
    """JPEG, PNG or WebP, 5 MB at most."""
    key = await services.users.replace_avatar(user.id, image)
    return ImageResponse(url=services.image_storage.public_url(key))


@router.delete(
    "/me/avatar",
    summary="Remove your avatar",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ERROR},
)
async def delete_avatar(user: CurrentUser, services: Services) -> None:
    await services.users.delete_avatar(user.id)


@router.put(
    "/me/background",
    summary="Replace your background image",
    openapi_extra=IMAGE_BODY,
    responses={401: ERROR},
)
async def replace_background(
    user: CurrentUser, image: UploadedImage, services: Services
) -> ImageResponse:
    """JPEG, PNG or WebP, 5 MB at most."""
    key = await services.users.replace_background(user.id, image)
    return ImageResponse(url=services.image_storage.public_url(key))


@router.delete(
    "/me/background",
    summary="Remove your background image",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ERROR},
)
async def delete_background(user: CurrentUser, services: Services) -> None:
    await services.users.delete_background(user.id)


@router.get("/{user_id}", summary="Read the profile of a user", responses={404: ERROR})
async def read_profile(user_id: UUID, services: Services) -> PublicProfile:
    return PublicProfile.of(await services.users.get(user_id), services.images)


@router.delete(
    "/{user_id}",
    summary="Delete the account of a user, as an admin",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ERROR, 403: ERROR, 404: ERROR},
)
async def delete_user(user_id: UUID, _: Admin, services: Services) -> None:
    """Also deletes everything this user added, images included. This cannot be undone."""
    await services.users.delete(user_id)
