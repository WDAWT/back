from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/health", tags=["health"])


class LiveResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


class ReadyResponse(BaseModel):
    status: Literal["ok"] = "ok"


@router.get("/live", summary="The process is running")
async def live(request: Request) -> LiveResponse:
    return LiveResponse(version=request.app.state.container.settings.app_version)


@router.get("/ready", summary="The API can receive traffic")
async def ready() -> ReadyResponse:
    # Lot 4 adds the database check.
    return ReadyResponse()
