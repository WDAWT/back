"""Receives an image as the raw body of a request.

A multipart form would go through a temporary file, which a read-only filesystem refuses.

    @router.put("/users/me/avatar", openapi_extra=IMAGE_BODY)
    async def put_avatar(user: CurrentUser, image: UploadedImage) -> ...:

The user comes first, so that the file of a visitor is refused without being read.
"""

from typing import Annotated, Any

from fastapi import Depends, Request

from src.domain.model.image import check_file_size

IMAGE_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            # Swagger shows a file picker for these types.
            media_type: {"schema": {"type": "string", "format": "binary"}}
            for media_type in ("image/jpeg", "image/png", "image/webp")
        },
    }
}


async def read_image(request: Request) -> bytes:
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        # While reading, so that a huge file never fills the memory.
        check_file_size(len(content))
    return bytes(content)


UploadedImage = Annotated[bytes, Depends(read_image)]
