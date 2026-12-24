from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.container import Container
from src.entrypoints.api.errors import ErrorResponse, register_error_handlers
from src.entrypoints.api.routers import health

API_PREFIX = "/api/v1"


def create_app(container: Container) -> FastAPI:
    settings = container.settings

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await container.database.close()

    app = FastAPI(
        title="WDAWT",
        description="What Drugs Are We Taking: share and track the food supplements you take.",
        version=settings.app_version,
        lifespan=lifespan,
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
    # Business routers are added here, lot by lot.
    api = APIRouter(prefix=API_PREFIX, responses={422: {"model": ErrorResponse}})
    app.include_router(api)
    return app
