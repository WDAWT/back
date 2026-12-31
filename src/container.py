"""The only place where dependencies are assembled."""

from dataclasses import dataclass

from src.adapters.default_images.packaged_images import PackagedDefaultImages
from src.adapters.pillow.image_converter import PillowImageConverter
from src.adapters.s3.image_storage import S3ImageStorage
from src.adapters.security.password_hasher import Argon2PasswordHasher
from src.adapters.security.token_provider import JwtTokenProvider
from src.adapters.smtp.mailer import SmtpMailer
from src.adapters.sqlalchemy.database import Database
from src.adapters.system_clock import SystemClock
from src.config import Settings
from src.domain.ports.clock import Clock
from src.domain.ports.default_image_files import DefaultImageFiles
from src.domain.ports.image_storage import ImageStorage
from src.domain.services.auth import AuthService
from src.domain.services.charts import ChartService
from src.domain.services.diet_days import DietDayService
from src.domain.services.email_links import EmailLinkService
from src.domain.services.exercises import ExerciseService
from src.domain.services.feedback import FeedbackService
from src.domain.services.foods import FoodService
from src.domain.services.health_charts import HealthChartService
from src.domain.services.health_entries import HealthEntryService
from src.domain.services.images import ImageService
from src.domain.services.meals import MealService
from src.domain.services.notifications import NotificationService
from src.domain.services.reminders import ReminderService
from src.domain.services.restock_calendars import RestockCalendarService
from src.domain.services.restock_emails import RestockEmailService
from src.domain.services.restocks import RestockService
from src.domain.services.supplements import SupplementService
from src.domain.services.users import UserService
from src.domain.services.workout_logs import WorkoutLogService
from src.domain.services.workouts import WorkoutService

# Where the API serves them: see src/entrypoints/api/routers/default_images.py.
DEFAULT_IMAGES_PATH = "/api/v1/default-images"


@dataclass(frozen=True)
class Container:
    settings: Settings
    database: Database
    auth: AuthService
    email_links: EmailLinkService
    image_storage: ImageStorage
    default_images: DefaultImageFiles
    images: ImageService
    users: UserService
    supplements: SupplementService
    restocks: RestockService
    foods: FoodService
    meals: MealService
    exercises: ExerciseService
    workouts: WorkoutService
    workout_logs: WorkoutLogService
    charts: ChartService
    diet_days: DietDayService
    feedback: FeedbackService
    health_entries: HealthEntryService
    health_charts: HealthChartService
    notifications: NotificationService
    reminders: ReminderService
    restock_emails: RestockEmailService
    restock_calendars: RestockCalendarService
    clock: Clock


def build_container(settings: Settings) -> Container:
    """Opens no connection: the API starts even when its services are not ready."""
    database = Database(settings.database_url.get_secret_value())
    image_storage = build_image_storage(settings)
    default_images = PackagedDefaultImages(
        f"{str(settings.api_public_url).rstrip('/')}{DEFAULT_IMAGES_PATH}"
    )
    images = ImageService(image_storage, PillowImageConverter(), default_images)
    clock = SystemClock()
    passwords = Argon2PasswordHasher()
    tokens = JwtTokenProvider(settings.jwt_secret.get_secret_value())
    mailer = SmtpMailer(
        host=settings.smtp_host,
        port=settings.smtp_port,
        security=settings.smtp_security,
        username=settings.smtp_username.get_secret_value(),
        password=settings.smtp_password.get_secret_value(),
        sender=settings.email_from,
    )
    return Container(
        settings=settings,
        database=database,
        auth=AuthService(
            unit_of_work=database.unit_of_work, passwords=passwords, tokens=tokens, clock=clock
        ),
        email_links=EmailLinkService(
            unit_of_work=database.unit_of_work,
            passwords=passwords,
            tokens=tokens,
            mailer=mailer,
            clock=clock,
            site_url=str(settings.site_url),
        ),
        image_storage=image_storage,
        default_images=default_images,
        images=images,
        users=UserService(database.unit_of_work, images, clock),
        supplements=SupplementService(database.unit_of_work, images, clock),
        restocks=RestockService(database.unit_of_work, clock),
        foods=FoodService(database.unit_of_work, clock),
        meals=MealService(database.unit_of_work, clock),
        exercises=ExerciseService(database.unit_of_work, clock),
        workouts=WorkoutService(database.unit_of_work, clock),
        workout_logs=WorkoutLogService(database.unit_of_work, clock),
        charts=ChartService(database.unit_of_work, clock),
        diet_days=DietDayService(database.unit_of_work, clock),
        feedback=FeedbackService(unit_of_work=database.unit_of_work, clock=clock),
        health_entries=HealthEntryService(unit_of_work=database.unit_of_work, clock=clock),
        health_charts=HealthChartService(database.unit_of_work, clock),
        notifications=NotificationService(database.unit_of_work, clock),
        reminders=ReminderService(database.unit_of_work, clock),
        restock_emails=RestockEmailService(
            unit_of_work=database.unit_of_work,
            tokens=tokens,
            mailer=mailer,
            clock=clock,
            site_url=str(settings.site_url),
        ),
        restock_calendars=RestockCalendarService(unit_of_work=database.unit_of_work, clock=clock),
        clock=clock,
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
