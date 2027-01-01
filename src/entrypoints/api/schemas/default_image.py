from typing import Self

from pydantic import BaseModel, Field

from src.domain.model.default_image import DefaultImage
from src.domain.ports.default_image_files import DefaultImageFiles


class DefaultImageResponse(BaseModel):
    id: str = Field(description="To send as the `default_image` of a supplement")
    name: str = Field(description="In French")
    name_en: str
    keywords: list[str] = Field(description="What else finds it, in both languages")
    url: str

    @classmethod
    def of(cls, image: DefaultImage, files: DefaultImageFiles) -> Self:
        return cls(
            id=image.id,
            name=image.name,
            name_en=image.name_en,
            keywords=list(image.keywords),
            url=files.public_url(image.id),
        )
