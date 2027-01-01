from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.image import ImageResponse
from src.entrypoints.api.schemas.supplement import (
    CreateSupplementRequest,
    EditSupplementRequest,
    MySupplement,
    SupplementResponse,
    fields_of,
)
from src.entrypoints.api.uploads import IMAGE_BODY, UploadedImage

router = APIRouter(tags=["supplements"])

ERROR = {"model": ErrorResponse}


# Before /users/{user_id}/supplements, which would take "me" for an identifier.
@router.get(
    "/users/me/supplements",
    summary="Read your own program, with what you have left",
    responses={401: ERROR},
)
async def read_my_program(user: CurrentUser, services: Services) -> list[MySupplement]:
    """From the first added to the last. Only you can see the stock and the run-out dates."""
    program = await services.restocks.program(user)
    return [
        MySupplement.with_stock(supplement, stock, services.images) for supplement, stock in program
    ]


@router.get(
    "/users/{user_id}/supplements", summary="Read the program of a user", responses={404: ERROR}
)
async def read_program(user_id: UUID, services: Services) -> list[SupplementResponse]:
    """From the first added to the last."""
    program = await services.supplements.of_user(user_id)
    return [SupplementResponse.of(supplement, services.images) for supplement in program]


@router.get("/supplements/{supplement_id}", summary="Read a supplement", responses={404: ERROR})
async def read_supplement(supplement_id: UUID, services: Services) -> SupplementResponse:
    return SupplementResponse.of(await services.supplements.get(supplement_id), services.images)


@router.post(
    "/supplements",
    summary="Add a supplement to your program",
    status_code=HTTPStatus.CREATED,
    responses={401: ERROR},
)
async def create_supplement(
    body: CreateSupplementRequest, user: CurrentUser, services: Services
) -> SupplementResponse:
    """Only the name and the dose are required.

    Add a photo afterwards, with its own route. Without one, `default_image` or the name gives an
    image.
    """
    supplement = await services.supplements.create(user, **fields_of(body))
    return SupplementResponse.of(supplement, services.images)


@router.patch(
    "/supplements/{supplement_id}",
    summary="Edit one of your supplements",
    responses={401: ERROR, 403: ERROR, 404: ERROR, 409: ERROR},
)
async def edit_supplement(
    supplement_id: UUID, body: EditSupplementRequest, user: CurrentUser, services: Services
) -> SupplementResponse:
    """Send only what changes. `null` clears an optional field.

    A new dose applies from today: the days already past keep the previous one. The unit cannot
    change once you have recorded a purchase, or once a meal uses this supplement. When it changes,
    send the nutrition again: the former values are erased.
    """
    supplement = await services.supplements.update(user, supplement_id, **fields_of(body))
    return SupplementResponse.of(supplement, services.images)


@router.delete(
    "/supplements/{supplement_id}",
    summary="Delete a supplement",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ERROR, 403: ERROR, 404: ERROR},
)
async def delete_supplement(supplement_id: UUID, user: CurrentUser, services: Services) -> None:
    """Also deletes its image and its restocks, and removes it from your meals.

    An admin can delete those of others.
    """
    await services.supplements.delete(user, supplement_id)


@router.put(
    "/supplements/{supplement_id}/image",
    summary="Add or replace the image of one of your supplements",
    responses={401: ERROR, 403: ERROR, 404: ERROR},
    openapi_extra=IMAGE_BODY,
)
async def replace_image(
    supplement_id: UUID, user: CurrentUser, image: UploadedImage, services: Services
) -> ImageResponse:
    """A JPEG, PNG or WebP file of 5 MB at most. It takes the place of the default image."""
    key = await services.supplements.replace_image(user, supplement_id, image)
    return ImageResponse(url=services.image_storage.public_url(key))


@router.delete(
    "/supplements/{supplement_id}/image",
    summary="Remove the image of one of your supplements",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ERROR, 403: ERROR, 404: ERROR},
)
async def delete_image(supplement_id: UUID, user: CurrentUser, services: Services) -> None:
    """The photo or the default image that was chosen. The name then finds one again."""
    await services.supplements.delete_image(user, supplement_id)
