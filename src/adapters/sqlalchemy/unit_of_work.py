from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.adapters.sqlalchemy.chart_repository import SqlAlchemyChartRepository
from src.adapters.sqlalchemy.daily_email_repository import SqlAlchemyDailyEmailRepository
from src.adapters.sqlalchemy.diet_day_repository import SqlAlchemyDietDayRepository
from src.adapters.sqlalchemy.email_link_repository import SqlAlchemyEmailLinkRepository
from src.adapters.sqlalchemy.exercise_repository import SqlAlchemyExerciseRepository
from src.adapters.sqlalchemy.feedback_repository import SqlAlchemyFeedbackRepository
from src.adapters.sqlalchemy.food_repository import SqlAlchemyFoodRepository
from src.adapters.sqlalchemy.health_chart_repository import SqlAlchemyHealthChartRepository
from src.adapters.sqlalchemy.health_entry_repository import SqlAlchemyHealthEntryRepository
from src.adapters.sqlalchemy.meal_repository import SqlAlchemyMealRepository
from src.adapters.sqlalchemy.notification_repository import SqlAlchemyNotificationRepository
from src.adapters.sqlalchemy.refresh_token_repository import SqlAlchemyRefreshTokenRepository
from src.adapters.sqlalchemy.restock_calendar_repository import (
    SqlAlchemyRestockCalendarRepository,
)
from src.adapters.sqlalchemy.restock_repository import SqlAlchemyRestockRepository
from src.adapters.sqlalchemy.supplement_repository import SqlAlchemySupplementRepository
from src.adapters.sqlalchemy.user_repository import SqlAlchemyUserRepository
from src.adapters.sqlalchemy.workout_log_repository import SqlAlchemyWorkoutLogRepository
from src.adapters.sqlalchemy.workout_repository import SqlAlchemyWorkoutRepository
from src.domain.ports.unit_of_work import UnitOfWork


class SqlAlchemyUnitOfWork(UnitOfWork):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def __aenter__(self) -> Self:
        self._session = self._sessions()
        self.users = SqlAlchemyUserRepository(self._session)
        self.refresh_tokens = SqlAlchemyRefreshTokenRepository(self._session)
        self.supplements = SqlAlchemySupplementRepository(self._session)
        self.restocks = SqlAlchemyRestockRepository(self._session)
        self.restock_calendars = SqlAlchemyRestockCalendarRepository(self._session)
        self.notifications = SqlAlchemyNotificationRepository(self._session)
        self.foods = SqlAlchemyFoodRepository(self._session)
        self.meals = SqlAlchemyMealRepository(self._session)
        self.exercises = SqlAlchemyExerciseRepository(self._session)
        self.workouts = SqlAlchemyWorkoutRepository(self._session)
        self.workout_logs = SqlAlchemyWorkoutLogRepository(self._session)
        self.charts = SqlAlchemyChartRepository(self._session)
        self.diet_days = SqlAlchemyDietDayRepository(self._session)
        self.email_links = SqlAlchemyEmailLinkRepository(self._session)
        self.daily_emails = SqlAlchemyDailyEmailRepository(self._session)
        self.feedback = SqlAlchemyFeedbackRepository(self._session)
        self.health_entries = SqlAlchemyHealthEntryRepository(self._session)
        self.health_charts = SqlAlchemyHealthChartRepository(self._session)
        return self

    async def __aexit__(self, *error: object) -> None:
        # Closing a session rolls back everything that was not committed.
        await self._session.close()

    async def snapshot(self) -> None:
        # Without it, each query of a transaction sees what the others have saved in the meantime.
        await self._session.connection(execution_options={"isolation_level": "REPEATABLE READ"})

    async def commit(self) -> None:
        await self._session.commit()
