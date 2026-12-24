"""The only place where dependencies are assembled."""

from dataclasses import dataclass

from src.adapters.pillow.image_converter import PillowImageConverter
from src.adapters.s3.image_storage import S3ImageStorage
from src.adapters.sqlalchemy.database import Database
from src.config import Settings
from src.domain.ports.image_storage import ImageStorage
from src.domain.services.images import ImageService


@dataclass(frozen=True)
class Container:
    settings: Settings
    database: Database
    image_storage: ImageStorage
    images: ImageService


def build_container(settings: Settings) -> Container:
    """Opens no connection: the API starts even when its services are not ready."""
    image_storage = build_image_storage(settings)
    return Container(
        settings=settings,
        database=Database(settings.database_url.get_secret_value()),
        image_storage=image_storage,
        images=ImageService(image_storage, PillowImageConverter()),
    )


def build_image_storage(settings: Settings) -> S3ImageStorage:
    return S3ImageStorage(
        endpoint_url=str(settings.s3_endpoint_url),
        public_url=str(settings.s3_public_url),
        region=settings.s3_region,
        bucket=settings.s3_bucket,
        access_key_id=settings.s3_access_key_id.get_secret_value(),
        secret_access_key=settings.s3_secret_access_key.get_secret_value(),
    )
