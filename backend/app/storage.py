"""All local filesystem access lives here.

No router or service builds runtime paths by hand. Every path is resolved and
verified to sit beneath the configured data root.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterator

from app.config import settings
from app.errors import (
    ArtifactNotFound,
    InvalidJobId,
    JobNotFound,
    StatusUnreadable,
    StorageFailure,
    UploadTooLarge,
)
from app.logging import get_logger
from app.schemas import STATUS_VERSION, JobStatus

log = get_logger("storage")

JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
STATUS_FILENAME = "status.json"
AUDIO_FILENAME = "audio.wav"
CHUNK_SIZE = 1024 * 1024  # 1 MiB

# Download allow-list. Arbitrary filenames can never be requested.
# kind -> (filename on disk, media type, suggested download name)
ARTIFACTS: dict[str, tuple[str, str, str]] = {
    "txt": ("transcript.txt", "text/plain; charset=utf-8", "transcript.txt"),
    "srt": ("transcript.srt", "application/x-subrip; charset=utf-8", "transcript.srt"),
    "json": ("transcript.json", "application/json; charset=utf-8", "transcript.json"),
    "notes": ("notes.md", "text/markdown; charset=utf-8", "notes.md"),
    "summary": ("summary.md", "text/markdown; charset=utf-8", "summary.md"),
}

_status_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


# --------------------------------------------------------------------- time
def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# ------------------------------------------------------------------ job ids
def new_job_id() -> str:
    """Server generated, unguessable, and filesystem safe by construction."""
    return uuid.uuid4().hex


def validate_job_id(job_id: str) -> str:
    if not isinstance(job_id, str) or not JOB_ID_PATTERN.match(job_id):
        raise InvalidJobId()
    return job_id


def _lock_for(job_id: str) -> threading.Lock:
    with _locks_guard:
        lock = _status_locks.get(job_id)
        if lock is None:
            lock = threading.Lock()
            _status_locks[job_id] = lock
        return lock


# -------------------------------------------------------------------- paths
def ensure_roots() -> None:
    settings.jobs_root.mkdir(parents=True, exist_ok=True)


def job_dir(job_id: str, create: bool = False) -> Path:
    validate_job_id(job_id)
    root = settings.jobs_root.resolve()
    candidate = (root / job_id).resolve()
    # Defence in depth: the resolved path must stay under the data root.
    if candidate != root and root not in candidate.parents:
        raise InvalidJobId()
    if create:
        candidate.mkdir(parents=True, exist_ok=True)
    elif not candidate.is_dir():
        raise JobNotFound()
    return candidate


def job_exists(job_id: str) -> bool:
    try:
        return (settings.jobs_root / validate_job_id(job_id)).is_dir()
    except InvalidJobId:
        return False


def audio_path(job_id: str) -> Path:
    return job_dir(job_id) / AUDIO_FILENAME


def artifact_path(job_id: str, kind: str) -> Path:
    if kind not in ARTIFACTS:
        raise ArtifactNotFound()
    filename, _, _ = ARTIFACTS[kind]
    return job_dir(job_id) / filename


def artifact_meta(kind: str) -> tuple[str, str, str]:
    if kind not in ARTIFACTS:
        raise ArtifactNotFound()
    return ARTIFACTS[kind]


def media_path(job_id: str) -> Path:
    """Locate the preserved original upload for a job."""
    directory = job_dir(job_id)
    for candidate in sorted(directory.glob("original.*")):
        if candidate.is_file():
            return candidate
    raise ArtifactNotFound("The original media file is no longer available.")


def normalize_extension(filename: str) -> str:
    """Take the extension only. A user filename is never used as a path."""
    return Path(filename or "").suffix.lower()


# ------------------------------------------------------------------- upload
def save_upload(job_id: str, source: BinaryIO, extension: str) -> tuple[Path, int]:
    """Stream an upload to disk in bounded chunks.

    Enforces the size limit while writing and removes partial output on
    failure so a half-written file is never left behind.
    """
    directory = job_dir(job_id, create=True)
    target = directory / f"original{extension}"
    written = 0
    try:
        with target.open("wb") as handle:
            while True:
                chunk = source.read(CHUNK_SIZE)
                if not chunk:
                    break
                written += len(chunk)
                if written > settings.MAX_UPLOAD_SIZE_BYTES:
                    raise UploadTooLarge(
                        f"That file is larger than the {settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB limit."
                    )
                handle.write(chunk)
    except UploadTooLarge:
        target.unlink(missing_ok=True)
        raise
    except OSError as exc:
        target.unlink(missing_ok=True)
        log.error("upload_save_failed", job_id=job_id, reason=type(exc).__name__)
        raise StorageFailure() from exc

    if written == 0:
        target.unlink(missing_ok=True)
        raise StorageFailure("The uploaded file was empty.")

    log.info("upload_saved", job_id=job_id, size_bytes=written, ext=extension)
    return target, written


# ------------------------------------------------------------------- status
def status_path(job_id: str) -> Path:
    return job_dir(job_id) / STATUS_FILENAME


def write_status(status: JobStatus) -> JobStatus:
    """Atomic status write: temp file in the same directory, then replace.

    Guarantees a poller never reads half-written JSON.
    """
    directory = job_dir(status.job_id, create=True)
    target = directory / STATUS_FILENAME
    # Keep the persisted/API key "json" while the Python attribute avoids
    # shadowing Pydantic's BaseModel.json method.
    payload = status.model_dump_json(indent=2, by_alias=True)

    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=directory, prefix=".status-", suffix=".tmp", delete=False
    )
    tmp_name = handle.name
    try:
        with handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except OSError as exc:
        Path(tmp_name).unlink(missing_ok=True)
        raise StorageFailure("Could not update the job status file.") from exc
    return status


def read_status(job_id: str) -> JobStatus:
    path = status_path(job_id)
    if not path.is_file():
        raise JobNotFound()
    try:
        raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StatusUnreadable() from exc
    try:
        return JobStatus.model_validate(raw)
    except Exception as exc:  # noqa: BLE001 - malformed or older status file
        raise StatusUnreadable() from exc


def update_status(job_id: str, mutate: Callable[[JobStatus], None]) -> JobStatus:
    """Read-modify-write a job status under a per-job lock."""
    with _lock_for(job_id):
        status = read_status(job_id)
        mutate(status)
        status.version = STATUS_VERSION
        status.updated_at = utc_now()
        return write_status(status)


def refresh_artifact_flags(status: JobStatus) -> None:
    """Artifact flags always reflect what is actually on disk."""
    directory = settings.jobs_root / status.job_id
    for kind, (filename, _, _) in ARTIFACTS.items():
        path = directory / filename
        present = path.is_file() and path.stat().st_size > 0
        field_name = "transcript_json" if kind == "json" else kind
        setattr(status.artifacts, field_name, present)


# ------------------------------------------------------------------ listing
def iter_job_ids() -> Iterator[str]:
    root = settings.jobs_root
    if not root.is_dir():
        return
    for entry in root.iterdir():
        if entry.is_dir() and JOB_ID_PATTERN.match(entry.name):
            yield entry.name


def list_statuses(limit: int | None = 50) -> list[JobStatus]:
    found: list[JobStatus] = []
    for job_id in iter_job_ids():
        try:
            found.append(read_status(job_id))
        except (JobNotFound, StatusUnreadable):
            continue
    found.sort(key=lambda s: s.created_at, reverse=True)
    return found if limit is None else found[:limit]


def write_text_artifact(job_id: str, kind: str, content: str) -> Path:
    path = artifact_path(job_id, kind)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)
    log.info("artifact_written", job_id=job_id, kind=kind, bytes=path.stat().st_size)
    return path


def delete_job(job_id: str) -> None:
    directory = job_dir(job_id)

    def make_writable_and_retry(function: Callable[[str], Any], path: str, exc_info: Any) -> None:
        """Clear Windows read-only attributes before retrying a failed removal."""
        exc = exc_info[1]
        if not isinstance(exc, PermissionError):
            raise exc
        try:
            current_mode = os.stat(path).st_mode
            os.chmod(path, current_mode | stat.S_IWRITE)
            function(path)
        except FileNotFoundError:
            # Another cleanup attempt may have removed it already.
            return

    # OneDrive and Windows media handlers can briefly hold files open. Retry
    # the tree after clearing read-only flags so a transient lock can clear.
    for attempt in range(4):
        try:
            shutil.rmtree(directory, onerror=make_writable_and_retry)
            return
        except FileNotFoundError:
            return
        except OSError as exc:
            if attempt < 3 and isinstance(exc, PermissionError):
                time.sleep(0.15 * (attempt + 1))
                continue
            log.error(
                "job_delete_failed",
                job_id=job_id,
                reason=type(exc).__name__,
                winerror=getattr(exc, "winerror", None),
                filename=Path(exc.filename).name if exc.filename else None,
            )
            raise StorageFailure("Could not delete this recording. Close any player using it and try again.") from exc
