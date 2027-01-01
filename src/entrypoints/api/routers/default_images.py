"""The images of the site for the supplements without a photo. Nothing here asks to log in."""

from typing import Annotated

from fastapi import APIRouter, Query, Response

from src.domain.exceptions import NotFoundError
from src.domain.model.automatic_image import automatic_image
from src.domain.model.default_image import DEFAULT_IMAGES
from src.domain.model.supplement import DoseUnit
from src.entrypoints.api.deps import Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.default_image import DefaultImageResponse

WEBP = "image/webp"
router = APIRouter(prefix="/default-images", tags=["default images"])


@router.get("", summary="Read the default images")
async def read_default_images(services: Services) -> list[DefaultImageResponse]:
    """To choose one for a supplement."""
    files = services.default_images
    return [DefaultImageResponse.of(image, files) for image in DEFAULT_IMAGES.values()]


@router.get("/automatic", summary="Find the image that a supplement gets without any choice")
async def find_automatic_image(
    name: Annotated[str, Query(max_length=100, description="The one of the supplement")],
    dose_unit: Annotated[DoseUnit, Query(description="For a plain image when no name matches")],
    services: Services,
) -> DefaultImageResponse:
    """To show it while the name is typed. Always answers one."""
    return DefaultImageResponse.of(automatic_image(name, dose_unit), services.default_images)


@router.get(
    "/{file_name}.webp",
    summary="Load a default image",
    response_class=Response,
    responses={200: {"content": {WEBP: {}}}, 404: {"model": ErrorResponse}},
)
async def load_default_image(file_name: str, services: Services) -> Response:
    """At the `url` of the image, which changes with its content."""
    content = services.default_images.read(f"{file_name}.webp")
    if content is None:
        raise NotFoundError("Image not found")
    headers = {"Cache-Control": "public, max-age=31536000, immutable"}
    return Response(content, media_type=WEBP, headers=headers)
