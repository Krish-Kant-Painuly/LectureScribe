"""Artifact downloads and media streaming.

Only allow-listed artifact kinds can be requested. A user-supplied filename
never reaches the filesystem.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from app import storage
from app.api.jobs import _require_owner
from app.api.auth import current_user
from app.errors import ArtifactNotFound, JobNotComplete
from app.logging import get_logger

router = APIRouter(prefix="/api/jobs", tags=["downloads"])
log = get_logger("api.downloads")

RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")
STREAM_CHUNK = 1024 * 512

MEDIA_TYPES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".mov": "video/quicktime",
    ".avi": "video/x-msvideo",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
}


def _safe_stem(filename: str) -> str:
    """Build a friendly download name from the original filename, safely."""
    stem = Path(filename or "lecture").stem
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "", stem).strip() or "lecture"
    return cleaned[:60]


@router.get("/{job_id}/download/{kind}")
def download(job_id: str, kind: str, user: dict = Depends(current_user)) -> FileResponse:
    _require_owner(job_id, user)
    filename, media_type, suffix = storage.artifact_meta(kind)
    path = storage.artifact_path(job_id, kind)

    if not path.is_file() or path.stat().st_size == 0:
        current = storage.read_status(job_id)
        if kind in ("txt", "srt", "json") and current.state not in ("completed", "failed"):
            raise JobNotComplete()
        raise ArtifactNotFound(f"The {kind} file has not been generated for this job.")

    status_now = storage.read_status(job_id)
    download_name = f"{_safe_stem(status_now.filename)}-{suffix}"
    log.info("download_requested", job_id=job_id, kind=kind)
    return FileResponse(path, media_type=media_type.split(";")[0], filename=download_name)


@router.get("/{job_id}/media")
def stream_media(job_id: str, request: Request, user: dict = Depends(current_user)) -> Response:
    """Serve the preserved original with HTTP range support.

    Range support is what makes the player seekable, which is what makes the
    click-a-line-to-jump-there transcript work.
    """
    _require_owner(job_id, user)
    path = storage.media_path(job_id)
    file_size = path.stat().st_size
    media_type = MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")

    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(
            path,
            media_type=media_type,
            headers={"Accept-Ranges": "bytes", "Content-Length": str(file_size)},
        )

    match = RANGE_RE.fullmatch(range_header.strip())
    if not match:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})

    raw_start, raw_end = match.groups()
    if raw_start:
        start = int(raw_start)
        end = int(raw_end) if raw_end else file_size - 1
    else:
        # Suffix range: last N bytes.
        length = int(raw_end or 0)
        start = max(0, file_size - length)
        end = file_size - 1

    end = min(end, file_size - 1)
    if start > end or start >= file_size:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})

    def iter_file():
        remaining = end - start + 1
        with path.open("rb") as handle:
            handle.seek(start)
            while remaining > 0:
                chunk = handle.read(min(STREAM_CHUNK, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(
        iter_file(),
        status_code=206,
        media_type=media_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(end - start + 1),
        },
    )
