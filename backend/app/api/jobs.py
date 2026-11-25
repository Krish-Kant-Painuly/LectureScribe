"""Job status, transcript preview, history, and AI generation triggers."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Query, Response, status

from app import storage, transcripts
from app.errors import ArtifactNotFound, JobNotComplete
from app.jobs import job_manager
from app.logging import get_logger
from app.schemas import (
    DerivedContentResponse,
    DerivedResponse,
    JobListResponse,
    JobStatus,
    JobSummary,
    RenameJobRequest,
    TranscriptResponse,
)

router = APIRouter(prefix="/api/jobs", tags=["jobs"])
log = get_logger("api.jobs")


@router.get("", response_model=JobListResponse)
def list_jobs(limit: int | None = Query(default=None, ge=1, le=10_000)) -> JobListResponse:
    """Recent jobs, newest first. Job folders already persist, so show them."""
    return JobListResponse(
        jobs=[
            JobSummary(
                job_id=item.job_id,
                filename=item.filename,
                state=item.state,
                progress=item.progress,
                created_at=item.created_at,
                duration_seconds=item.duration_seconds,
            )
            for item in storage.list_statuses(limit=limit)
        ]
    )


@router.get("/{job_id}", response_model=JobStatus)
def get_job(job_id: str) -> JobStatus:
    storage.validate_job_id(job_id)
    return storage.read_status(job_id)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: str) -> Response:
    """Delete a finished recording and all files saved for its job."""
    storage.validate_job_id(job_id)
    job_manager.delete_job(job_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{job_id}/name", response_model=JobStatus)
def rename_job(job_id: str, request: RenameJobRequest) -> JobStatus:
    """Change a recording's display name while preserving its file extension."""
    storage.validate_job_id(job_id)

    def apply_name(job: JobStatus) -> None:
        extension = Path(job.filename).suffix
        job.filename = f"{request.name}{extension}"

    return storage.update_status(job_id, apply_name)


@router.get("/{job_id}/transcript", response_model=TranscriptResponse)
def get_transcript(job_id: str) -> TranscriptResponse:
    """Structured transcript for in-browser preview and click-to-seek."""
    storage.validate_job_id(job_id)
    path = storage.artifact_path(job_id, "json")
    if not path.is_file():
        status_now = storage.read_status(job_id)
        if status_now.state == "failed":
            raise ArtifactNotFound("This job failed, so there is no transcript.")
        raise JobNotComplete()
    result = transcripts.load_transcript_json(path)
    return TranscriptResponse(
        job_id=job_id,
        language=result.language,
        duration=result.duration,
        text=result.text,
        segments=result.segments,
    )


@router.post("/{job_id}/generate/{kind}", response_model=DerivedResponse, status_code=status.HTTP_202_ACCEPTED)
def generate(job_id: str, kind: str) -> DerivedResponse:
    """Kick off notes or summary generation from the existing transcript."""
    storage.validate_job_id(job_id)
    if kind not in ("notes", "summary"):
        raise ArtifactNotFound()
    updated = job_manager.request_derived(job_id, kind)
    stage = getattr(updated.stages, kind)
    return DerivedResponse(job_id=job_id, kind=kind, status=stage.status, message=stage.message)


@router.get("/{job_id}/content/{kind}", response_model=DerivedContentResponse)
def get_derived_content(job_id: str, kind: str) -> DerivedContentResponse:
    """Raw Markdown for notes or summary, for rendering in the browser."""
    storage.validate_job_id(job_id)
    if kind not in ("notes", "summary"):
        raise ArtifactNotFound()
    path = storage.artifact_path(job_id, kind)
    if not path.is_file():
        raise ArtifactNotFound(f"The {kind} have not been generated yet.")
    return DerivedContentResponse(job_id=job_id, kind=kind, content=path.read_text(encoding="utf-8"))
