"""Upload endpoint.

Validates the request, hands the stream to the job manager, and returns
immediately with a job id. Never runs the pipeline inline.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile, status

from app.config import settings
from app.api.auth import current_user
from app.errors import InvalidUpload, UploadTooLarge
from app.jobs import job_manager
from app.logging import get_logger
from app.schemas import UploadResponse

router = APIRouter(prefix="/api", tags=["upload"])
log = get_logger("api.upload")


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
def upload(request: Request, file: UploadFile = File(...), user: dict = Depends(current_user)) -> UploadResponse:
    return _create_upload(request, file, user, media_type="video")


@router.post("/upload/audio", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
def upload_audio(request: Request, file: UploadFile = File(...), user: dict = Depends(current_user)) -> UploadResponse:
    return _create_upload(request, file, user, media_type="audio")


def _create_upload(request: Request, file: UploadFile, user: dict, media_type: str) -> UploadResponse:
    # Sync endpoint on purpose: FastAPI runs it in a worker thread, so the
    # blocking disk write never stalls the event loop.
    filename = (file.filename or "").strip()
    if not filename:
        raise InvalidUpload("No file was provided.")

    log.info("upload_received", filename=filename, content_type=file.content_type, media_type=media_type)

    # Cheap rejection before writing anything to disk.
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.MAX_UPLOAD_SIZE_BYTES:
        limit_mb = settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)
        raise UploadTooLarge(f"That file is larger than the {limit_mb} MB limit.")

    job = job_manager.create_job(filename, file.file, owner_id=user["id"], media_type=media_type)
    return UploadResponse(job_id=job.job_id, state=job.state, filename=job.filename, source_type=job.source_type)
