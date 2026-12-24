from pydantic import BaseModel, Field


class ImageResponse(BaseModel):
    url: str = Field(description="Address of the new image. It changes with each image.")
