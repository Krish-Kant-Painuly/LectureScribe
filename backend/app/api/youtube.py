"""Create transcript jobs from a YouTube URL without downloading media."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.auth import current_user
from app.jobs import job_manager
from app.schemas import YouTubeRequest, YouTubeResponse
from app.youtube import normalize_youtube_url

router = APIRouter(prefix="/api", tags=["youtube"])


@router.post("/youtube", response_model=YouTubeResponse, status_code=status.HTTP_202_ACCEPTED)
def transcribe_youtube(request: YouTubeRequest, user: dict = Depends(current_user)) -> YouTubeResponse:
    """Queue retrieval of existing YouTube captions for a single video URL."""
    url, video_id = normalize_youtube_url(request.url)
    job = job_manager.create_youtube_job(url, video_id, owner_id=user["id"])
    return YouTubeResponse(
        job_id=job.job_id,
        state=job.state,
        filename=job.filename,
        youtube_video_id=video_id,
    )
