"""The only place where dependencies are assembled."""

from dataclasses import dataclass

from src.adapters.pillow.image_converter import PillowImageConverter
from src.adapters.s3.image_storage import S3ImageStorage
from src.adapters.security.password_hasher import Argon2PasswordHasher
from src.adapters.security.token_provider import JwtTokenProvider
from src.adapters.sqlalchemy.database import Database
from src.adapters.system_clock import SystemClock
from src.config import Settings
from src.domain.ports.image_storage import ImageStorage
from src.domain.services.auth import AuthService
from src.domain.services.diet_days import DietDayService
from src.domain.services.foods import FoodService
from src.domain.services.images import ImageService
from src.domain.services.meals import MealService
from src.domain.services.notifications import NotificationService
from src.domain.services.reminders import ReminderService
from src.domain.services.restocks import RestockService
from src.domain.services.supplements import SupplementService
from src.domain.services.users import UserService


@dataclass(frozen=True)
class Container:
    settings: Settings
    database: Database
    auth: AuthService
    image_storage: ImageStorage
    images: ImageService
    users: UserService
    supplements: SupplementService
    restocks: RestockService
    foods: FoodService
    meals: MealService
    diet_days: DietDayService
    notifications: NotificationService
    reminders: ReminderService


def build_container(settings: Settings) -> Container:
    """Opens no connection: the API starts even when its services are not ready."""
    database = Database(settings.database_url.get_secret_value())
    image_storage = build_image_storage(settings)
    images = ImageService(image_storage, PillowImageConverter())
    clock = SystemClock()
    return Container(
        settings=settings,
        database=database,
        auth=AuthService(
            unit_of_work=database.unit_of_work,
            passwords=Argon2PasswordHasher(),
            tokens=JwtTokenProvider(settings.jwt_secret.get_secret_value()),
            clock=clock,
        ),
        image_storage=image_storage,
        images=images,
        users=UserService(database.unit_of_work, images, clock),
        supplements=SupplementService(database.unit_of_work, images, clock),
        restocks=RestockService(database.unit_of_work, clock),
        foods=FoodService(database.unit_of_work, clock),
        meals=MealService(database.unit_of_work, clock),
        diet_days=DietDayService(database.unit_of_work, clock),
        notifications=NotificationService(database.unit_of_work, clock),
        reminders=ReminderService(database.unit_of_work, clock),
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
