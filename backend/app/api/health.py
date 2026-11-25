"""Health check. Must never load a model or touch a job."""

from __future__ import annotations

from fastapi import APIRouter

from app import audio
from app.config import settings
from app.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        app=settings.APP_NAME,
        ffmpeg=audio.ffmpeg_available(),
        ai_enabled=settings.ai_enabled,
        ai_provider=settings.ai_provider,
        whisper_model=settings.WHISPER_MODEL,
        whisper_device=settings.WHISPER_DEVICE,
    )
