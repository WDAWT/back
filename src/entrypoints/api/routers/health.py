from http import HTTPStatus
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.entrypoints.api.deps import Services
from src.entrypoints.api.errors import ErrorResponse

router = APIRouter(prefix="/health", tags=["health"])


class LiveResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


class ReadyResponse(BaseModel):
    status: Literal["ok"] = "ok"


@router.get("/live", summary="The process is running")
async def live(services: Services) -> LiveResponse:
    return LiveResponse(version=services.settings.app_version)


@router.get(
    "/ready",
    summary="The API can receive traffic",
    responses={
        503: {
            "model": ErrorResponse,
            "description": "The database does not answer, or its schema is older than the API",
        }
    },
)
async def ready(services: Services) -> ReadyResponse:
    problem = await services.database.problem()
    if problem:
        raise HTTPException(HTTPStatus.SERVICE_UNAVAILABLE, problem)
    return ReadyResponse()
