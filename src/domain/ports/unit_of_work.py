from abc import ABC, abstractmethod
from typing import Self

from src.domain.ports.chart_repository import ChartRepository
from src.domain.ports.daily_email_repository import DailyEmailRepository
from src.domain.ports.diet_day_repository import DietDayRepository
from src.domain.ports.email_link_repository import EmailLinkRepository
from src.domain.ports.exercise_repository import ExerciseRepository
from src.domain.ports.feedback_repository import FeedbackRepository
from src.domain.ports.food_repository import FoodRepository
from src.domain.ports.health_chart_repository import HealthChartRepository
from src.domain.ports.health_entry_repository import HealthEntryRepository
from src.domain.ports.meal_repository import MealRepository
from src.domain.ports.notification_repository import NotificationRepository
from src.domain.ports.refresh_token_repository import RefreshTokenRepository
from src.domain.ports.restock_calendar_repository import RestockCalendarRepository
from src.domain.ports.restock_repository import RestockRepository
from src.domain.ports.supplement_repository import SupplementRepository
from src.domain.ports.user_repository import UserRepository
from src.domain.ports.workout_log_repository import WorkoutLogRepository
from src.domain.ports.workout_repository import WorkoutRepository


class UnitOfWork(ABC):
    """The transaction of a use case: everything it writes is saved together, or not at all.

        async with self._unit_of_work() as work:
            ...
            await work.commit()

    Leaving the block without `commit`, because of an error or an oversight, saves nothing.
    The repositories are attributes of the unit of work, so they all share its transaction.
    """

    users: UserRepository
    refresh_tokens: RefreshTokenRepository
    supplements: SupplementRepository
    restocks: RestockRepository
    restock_calendars: RestockCalendarRepository
    notifications: NotificationRepository
    foods: FoodRepository
    meals: MealRepository
    exercises: ExerciseRepository
    workouts: WorkoutRepository
    workout_logs: WorkoutLogRepository
    charts: ChartRepository
    diet_days: DietDayRepository
    email_links: EmailLinkRepository
    daily_emails: DailyEmailRepository
    feedback: FeedbackRepository
    health_entries: HealthEntryRepository
    health_charts: HealthChartRepository

    @abstractmethod
    async def __aenter__(self) -> Self: ...

    @abstractmethod
    async def __aexit__(self, *error: object) -> None: ...

    @abstractmethod
    async def snapshot(self) -> None:
        """Everything read from here on is as it was at one same moment.

        For a use case that reads something and the right to read it. Call it before reading
        anything, and change nothing afterwards.
        """

    @abstractmethod
    async def commit(self) -> None: ...
