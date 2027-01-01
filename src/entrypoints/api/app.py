from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.container import Container
from src.entrypoints.api.errors import ErrorResponse, register_error_handlers
from src.entrypoints.api.routers import (
    admin,
    auth,
    calendars,
    charts,
    default_images,
    diet_days,
    exercises,
    feedback,
    foods,
    health,
    health_charts,
    health_entries,
    meals,
    notifications,
    restock_emails,
    restocks,
    supplements,
    users,
    workout_logs,
    workouts,
)
from src.entrypoints.scheduler.jobs import create_scheduler

API_PREFIX = "/api/v1"


def create_app(container: Container) -> FastAPI:
    settings = container.settings

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        scheduler = create_scheduler(container)
        scheduler.start()
        yield
        scheduler.shutdown()
        await container.database.close()

    app = FastAPI(
        title="WDAWT",
        description=(
            "What Drugs Are We Taking: share and track the food supplements you take, the meals you"
            " take them with, your workouts and your progress, and how you feel."
        ),
        version=settings.app_version,
        lifespan=lifespan,
        # Stays logged in when the page is reloaded.
        swagger_ui_parameters={"persistAuthorization": True},
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)

    app.include_router(health.router)
    api = APIRouter(prefix=API_PREFIX, responses={422: {"model": ErrorResponse}})
    api.include_router(auth.router)
    api.include_router(users.router)
    api.include_router(supplements.router)
    api.include_router(default_images.router)
    api.include_router(restocks.router)
    api.include_router(foods.router)
    api.include_router(meals.router)
    api.include_router(exercises.router)
    api.include_router(workouts.router)
    api.include_router(workout_logs.router)
    api.include_router(charts.router)
    api.include_router(diet_days.router)
    api.include_router(feedback.router)
    api.include_router(health_entries.router)
    api.include_router(health_charts.router)
    api.include_router(notifications.router)
    api.include_router(restock_emails.router)
    api.include_router(calendars.router)
    api.include_router(admin.router)
    app.include_router(api)
    app.include_router(calendars.files_router)
    return app
