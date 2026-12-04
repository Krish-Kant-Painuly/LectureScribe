"""Job status, transcript preview, history, and AI generation triggers."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app import database, storage, transcripts
from app.api.auth import current_user
from app.cancellation import RequestCancelled, cancel_ask, finish_ask, register_ask
from app.errors import ArtifactNotFound, JobNotComplete, JobNotFound
from app.jobs import job_manager
from app.logging import get_logger
from app.rag import answer_question
from app.schemas import (
    AskHistoryResponse,
    AskQuestionRequest,
    AskTurnResponse,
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
def list_jobs(limit: int | None = Query(default=None, ge=1, le=10_000), user: dict = Depends(current_user)) -> JobListResponse:
    """Recent jobs, newest first. Job folders already persist, so show them."""
    owned_ids = database.list_owned_job_ids(user["id"])
    owned = [item for item in storage.list_statuses(limit=None) if item.job_id in owned_ids]
    if limit is not None:
        owned = owned[:limit]
    return JobListResponse(
        jobs=[
            JobSummary(
                job_id=item.job_id,
                filename=item.filename,
                source_type=item.source_type,
                youtube_video_id=item.youtube_video_id,
                media_ext=item.media_ext,
                state=item.state,
                progress=item.progress,
                created_at=item.created_at,
                duration_seconds=item.duration_seconds,
            )
            for item in owned
        ]
    )


def _require_owner(job_id: str, user: dict) -> None:
    storage.validate_job_id(job_id)
    if not database.owns_job(job_id, user["id"]):
        raise JobNotFound()


@router.get("/{job_id}", response_model=JobStatus)
def get_job(job_id: str, user: dict = Depends(current_user)) -> JobStatus:
    _require_owner(job_id, user)
    return storage.read_status(job_id)


@router.post("/{job_id}/cancel", response_model=JobStatus)
def cancel_job(job_id: str, user: dict = Depends(current_user)) -> JobStatus:
    """Stop an active upload or YouTube transcription."""
    _require_owner(job_id, user)
    return job_manager.cancel_job(job_id)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: str, user: dict = Depends(current_user)) -> Response:
    """Delete a finished recording and all files saved for its job."""
    _require_owner(job_id, user)
    job_manager.delete_job(job_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{job_id}/name", response_model=JobStatus)
def rename_job(job_id: str, request: RenameJobRequest, user: dict = Depends(current_user)) -> JobStatus:
    """Change a recording's display name while preserving its file extension."""
    _require_owner(job_id, user)

    def apply_name(job: JobStatus) -> None:
        extension = Path(job.filename).suffix
        job.filename = f"{request.name}{extension}"

    return storage.update_status(job_id, apply_name)


@router.get("/{job_id}/transcript", response_model=TranscriptResponse)
def get_transcript(job_id: str, user: dict = Depends(current_user)) -> TranscriptResponse:
    """Structured transcript for in-browser preview and click-to-seek."""
    _require_owner(job_id, user)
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
def generate(job_id: str, kind: str, user: dict = Depends(current_user)) -> DerivedResponse:
    """Kick off notes or summary generation from the existing transcript."""
    _require_owner(job_id, user)
    if kind not in ("notes", "summary"):
        raise ArtifactNotFound()
    updated = job_manager.request_derived(job_id, kind)
    stage = getattr(updated.stages, kind)
    return DerivedResponse(job_id=job_id, kind=kind, status=stage.status, message=stage.message)


@router.get("/{job_id}/content/{kind}", response_model=DerivedContentResponse)
def get_derived_content(job_id: str, kind: str, user: dict = Depends(current_user)) -> DerivedContentResponse:
    """Raw Markdown for notes or summary, for rendering in the browser."""
    _require_owner(job_id, user)
    if kind not in ("notes", "summary"):
        raise ArtifactNotFound()
    path = storage.artifact_path(job_id, kind)
    if not path.is_file():
        raise ArtifactNotFound(f"The {kind} have not been generated yet.")
    return DerivedContentResponse(job_id=job_id, kind=kind, content=path.read_text(encoding="utf-8"))


@router.get("/{job_id}/ask", response_model=AskHistoryResponse)
def get_ask_history(job_id: str, user: dict = Depends(current_user)) -> AskHistoryResponse:
    _require_owner(job_id, user)
    job_manager.warm_ask_index(job_id)
    return AskHistoryResponse(messages=database.list_ask_messages(job_id, user["id"]))


@router.post("/{job_id}/ask", response_model=AskTurnResponse)
def ask_about_job(job_id: str, request: AskQuestionRequest, user: dict = Depends(current_user)) -> AskTurnResponse:
    _require_owner(job_id, user)
    request_id = str(request.request_id) if request.request_id else None
    cancellation = register_ask(job_id, request_id) if request_id else None
    try:
        history = database.list_ask_messages(job_id, user["id"], limit=20)
        answer, sources = answer_question(job_id, request.question, history, cancellation)
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        user_message, assistant_message = database.save_ask_turn(
            job_id,
            user["id"],
            request.question,
            answer,
            [source.model_dump() for source in sources],
        )
        return AskTurnResponse(user_message=user_message, assistant_message=assistant_message)
    except RequestCancelled:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    finally:
        if request_id and cancellation is not None:
            finish_ask(job_id, request_id, cancellation)


@router.post("/{job_id}/ask/{request_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_ask_generation(
    job_id: str,
    request_id: UUID,
    user: dict = Depends(current_user),
) -> Response:
    _require_owner(job_id, user)
    cancel_ask(job_id, str(request_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
