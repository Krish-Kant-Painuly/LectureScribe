"""Job orchestration.

The only module that coordinates the full pipeline. Owns the executors and
every status transition.

Two separate executors on purpose:
  * transcription: 1 worker by default, because Whisper is the memory hog
  * derived (notes/summary): text only, so an AI request never has to wait
    behind a 40 minute transcription
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import BinaryIO

from app import audio, database, storage, transcription, transcripts
from app.ai import warm_local_provider
from app.config import settings
from app.errors import (
    AlreadyRunning,
    AppError,
    ArtifactNotFound,
    InvalidUpload,
    JobCancelled,
    JobNotComplete,
    ProcessingFailure,
)
from app.generation import GENERATORS
from app.logging import get_logger
from app.rag import forget_index, prepare_index
from app.schemas import Artifacts, ErrorInfo, JobStatus, Stages, TranscriptionResult
from app.youtube import fetch_youtube_captions

log = get_logger("jobs")

# Honest progress bands. Transcription reports real progress inside its band.
PROGRESS = {
    "queued": 3,
    "extracting_audio": 8,
    "transcribe_start": 15,
    "transcribe_end": 88,
    "generating_artifacts": 92,
    "completed": 100,
}

ACTIVE_STATES = {"queued", "extracting_audio", "transcribing", "generating_artifacts"}


class JobManager:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, settings.MAX_WORKERS), thread_name_prefix="transcribe"
        )
        self._derived_executor = ThreadPoolExecutor(
            max_workers=max(1, settings.DERIVED_MAX_WORKERS), thread_name_prefix="derived"
        )
        self._ask_index_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ask-index")
        self._indexing_jobs: set[str] = set()
        self._running_derived: set[tuple[str, str]] = set()
        self._cancel_events: dict[str, threading.Event] = {}
        self._guard = threading.Lock()
        self._shutdown = False

    # ------------------------------------------------------------- lifecycle
    def startup(self) -> None:
        """Make the worker pools available for this application lifespan.

        The module-level manager can be reused by multiple app lifespans (for
        example, FastAPI TestClient instances). Executors cannot be restarted
        after shutdown, so replace them before accepting work again.
        """
        with self._guard:
            if not self._shutdown:
                return
            self._executor = ThreadPoolExecutor(
                max_workers=max(1, settings.MAX_WORKERS), thread_name_prefix="transcribe"
            )
            self._derived_executor = ThreadPoolExecutor(
                max_workers=max(1, settings.DERIVED_MAX_WORKERS), thread_name_prefix="derived"
            )
            self._ask_index_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ask-index")
            self._indexing_jobs.clear()
            self._cancel_events.clear()
            self._shutdown = False

    def shutdown(self) -> None:
        with self._guard:
            if self._shutdown:
                return
            self._shutdown = True
            executor = self._executor
            derived_executor = self._derived_executor
            ask_index_executor = self._ask_index_executor
        executor.shutdown(wait=False, cancel_futures=True)
        derived_executor.shutdown(wait=False, cancel_futures=True)
        ask_index_executor.shutdown(wait=False, cancel_futures=True)

    def warm_ask_index(self, job_id: str) -> None:
        """Prepare Ask AI retrieval in the background without delaying page loads."""
        with self._guard:
            if self._shutdown or job_id in self._indexing_jobs:
                return
            self._indexing_jobs.add(job_id)
            try:
                self._ask_index_executor.submit(self._run_ask_index, job_id)
            except RuntimeError:
                self._indexing_jobs.discard(job_id)

    def _run_ask_index(self, job_id: str) -> None:
        try:
            prepare_index(job_id)
            warm_local_provider()
        except Exception as exc:  # noqa: BLE001 - Ask AI must never make transcription fail.
            log.warning("ask_index_preparation_failed", job_id=job_id, reason=type(exc).__name__)
        finally:
            with self._guard:
                self._indexing_jobs.discard(job_id)

    def reap_interrupted_jobs(self) -> int:
        """Mark jobs left mid-flight by a previous run as failed.

        The MVP does not claim durable execution recovery, so it says so
        honestly instead of leaving a job spinning forever in the UI.
        """
        reaped = 0
        for status in storage.list_statuses(limit=500):
            if status.state not in ACTIVE_STATES:
                continue

            def mutate(current: JobStatus) -> None:
                current.state = "failed"
                current.message = "Interrupted when the backend restarted"
                current.error = ErrorInfo(
                    code="INTERRUPTED",
                    message="This job was interrupted by a backend restart. Please upload the file again.",
                )
                for stage in (current.stages.audio, current.stages.transcription, current.stages.artifacts):
                    if stage.status in ("pending", "running"):
                        stage.status = "failed"

            try:
                storage.update_status(status.job_id, mutate)
                reaped += 1
            except AppError:
                continue
        if reaped:
            log.info("interrupted_jobs_reaped", count=reaped)
        return reaped

    # ---------------------------------------------------------------- upload
    def validate_filename(self, filename: str, media_type: str = "video") -> str:
        extension = storage.normalize_extension(filename)
        if not extension:
            raise InvalidUpload("That file has no extension, so its type cannot be determined.")
        if media_type == "audio":
            supported = settings.allowed_audio_extensions
            media_label = "audio"
        else:
            supported = settings.allowed_video_extensions
            media_label = "video"
        if extension not in supported:
            allowed = ", ".join(sorted(supported))
            raise InvalidUpload(f"{extension} is not a supported {media_label} format. Try one of: {allowed}")
        return extension

    def create_job(
        self, filename: str, stream: BinaryIO, owner_id: int | None = None, media_type: str = "video"
    ) -> JobStatus:
        if media_type not in ("audio", "video"):
            raise InvalidUpload("Choose either a video or audio file.")
        extension = self.validate_filename(filename, media_type)
        job_id = storage.new_job_id()
        storage.job_dir(job_id, create=True)

        _, size = storage.save_upload(job_id, stream, extension)

        now = storage.utc_now()
        status = JobStatus(
            job_id=job_id,
            state="queued",
            progress=PROGRESS["queued"],
            message="Queued for processing",
            filename=filename,
            source_type="audio" if media_type == "audio" else "upload",
            media_ext=extension,
            size_bytes=size,
            created_at=now,
            updated_at=now,
            model=settings.WHISPER_MODEL,
            artifacts=Artifacts(),
            stages=Stages(),
        )
        status.stages.audio.status = "pending"
        status.stages.transcription.status = "pending"
        status.stages.artifacts.status = "pending"
        storage.write_status(status)
        if owner_id is not None:
            database.assign_job(job_id, owner_id)

        log.info("job_created", job_id=job_id, size_bytes=size, ext=extension)
        with self._guard:
            self._cancel_events[job_id] = threading.Event()
        self._executor.submit(self._process, job_id)
        return status

    def create_youtube_job(self, url: str, video_id: str, owner_id: int | None = None) -> JobStatus:
        """Queue caption retrieval for one validated YouTube video."""
        job_id = storage.new_job_id()
        storage.job_dir(job_id, create=True)
        now = storage.utc_now()
        status = JobStatus(
            job_id=job_id,
            state="queued",
            progress=PROGRESS["queued"],
            message="Preparing YouTube transcript",
            filename=f"YouTube video {video_id}",
            source_type="youtube",
            youtube_video_id=video_id,
            created_at=now,
            updated_at=now,
            model="youtube-captions",
            artifacts=Artifacts(),
            stages=Stages(),
        )
        status.stages.transcription.status = "pending"
        status.stages.artifacts.status = "pending"
        storage.write_status(status)
        if owner_id is not None:
            database.assign_job(job_id, owner_id)
        with self._guard:
            self._cancel_events[job_id] = threading.Event()
        self._executor.submit(self._process_youtube, job_id, url, video_id)
        log.info("youtube_job_created", job_id=job_id, video_id=video_id)
        return status

    # -------------------------------------------------------------- pipeline
    def _set_stage(self, job_id: str, stage_name: str, stage_status: str, message: str | None = None) -> None:
        def mutate(current: JobStatus) -> None:
            if current.state == "cancelled":
                return
            stage = getattr(current.stages, stage_name)
            stage.status = stage_status
            stage.message = message
            stage.updated_at = storage.utc_now()

        storage.update_status(job_id, mutate)

    def _set_state(self, job_id: str, state: str, progress: int, message: str) -> None:
        def mutate(current: JobStatus) -> None:
            if current.state == "cancelled":
                return
            current.state = state  # type: ignore[assignment]
            current.progress = progress
            current.message = message

        storage.update_status(job_id, mutate)
        log.info("job_stage_changed", job_id=job_id, state=state, progress=progress)

    def _fail(self, job_id: str, error: AppError, stage_name: str | None = None) -> None:
        def mutate(current: JobStatus) -> None:
            if current.state == "cancelled":
                return
            current.state = "failed"
            current.message = "Processing failed"
            current.error = ErrorInfo(code=error.code, message=error.message, details=error.details)
            if stage_name:
                stage = getattr(current.stages, stage_name)
                stage.status = "failed"
                stage.message = error.message
                stage.updated_at = storage.utc_now()

        try:
            storage.update_status(job_id, mutate)
        except AppError:
            log.error("status_write_failed_during_failure", job_id=job_id)
        log.error("job_failed", job_id=job_id, code=error.code)

    def _cancel_event(self, job_id: str) -> threading.Event:
        with self._guard:
            return self._cancel_events.setdefault(job_id, threading.Event())

    def _check_cancelled(self, job_id: str) -> None:
        if self._cancel_event(job_id).is_set():
            raise JobCancelled()

    def _clean_cancelled_artifacts(self, job_id: str) -> None:
        directory = storage.job_dir(job_id)
        for filename in ("transcript.txt", "transcript.srt", "transcript.json", "audio.wav"):
            try:
                (directory / filename).unlink(missing_ok=True)
            except OSError as exc:
                log.warning("cancelled_artifact_cleanup_failed", job_id=job_id, file=filename, reason=type(exc).__name__)

    def cancel_job(self, job_id: str) -> JobStatus:
        """Mark an active transcription cancelled and signal its worker."""
        with self._guard:
            current = storage.read_status(job_id)
            if current.state == "cancelled" or current.state not in ACTIVE_STATES:
                return current
            event = self._cancel_events.setdefault(job_id, threading.Event())
            event.set()

            def mark_cancelled(status: JobStatus) -> None:
                if status.state not in ACTIVE_STATES:
                    return
                status.state = "cancelled"
                status.message = "Transcription stopped"
                status.error = None
                for stage in (status.stages.audio, status.stages.transcription, status.stages.artifacts):
                    if stage.status in ("pending", "running"):
                        stage.status = "idle"
                        stage.message = "Stopped by user"
                        stage.updated_at = storage.utc_now()
                status.artifacts.txt = False
                status.artifacts.srt = False
                status.artifacts.transcript_json = False

            cancelled = storage.update_status(job_id, mark_cancelled)
        log.info("job_cancelled", job_id=job_id)
        return cancelled

    def delete_job(self, job_id: str) -> None:
        """Delete a finished job without racing a processing or AI worker."""
        with self._guard:
            status = storage.read_status(job_id)
            derived_running = any(running_job == job_id for running_job, _ in self._running_derived)
            if status.state in ACTIVE_STATES or derived_running:
                raise JobNotComplete(
                    "This recording is still processing or generating content. Try deleting it again when finished."
                )
            storage.delete_job(job_id)
            database.remove_job(job_id)
            forget_index(job_id)
        log.info("job_deleted", job_id=job_id)

    def _process(self, job_id: str) -> None:
        """The whole core pipeline. Runs in a worker thread."""
        stage = "audio"
        try:
            self._check_cancelled(job_id)
            media = storage.media_path(job_id)

            # ---- stage 1: normalize audio
            self._set_state(job_id, "extracting_audio", PROGRESS["extracting_audio"], "Extracting audio")
            self._set_stage(job_id, "audio", "running")
            info = audio.extract_audio(media, storage.audio_path(job_id), cancel_event=self._cancel_event(job_id))
            self._check_cancelled(job_id)
            self._set_stage(job_id, "audio", "ready", f"{info.sample_rate} Hz mono WAV")

            def mutate_duration(current: JobStatus) -> None:
                current.duration_seconds = round(info.duration, 2)

            storage.update_status(job_id, mutate_duration)

            # ---- stage 2: transcribe
            stage = "transcription"
            self._set_state(job_id, "transcribing", PROGRESS["transcribe_start"], "Transcribing audio")
            self._set_stage(job_id, "transcription", "running", f"Model: {settings.WHISPER_MODEL}")

            span = PROGRESS["transcribe_end"] - PROGRESS["transcribe_start"]
            reported = {"value": PROGRESS["transcribe_start"]}

            def on_progress(fraction: float) -> None:
                if self._cancel_event(job_id).is_set():
                    return
                value = PROGRESS["transcribe_start"] + int(span * max(0.0, min(1.0, fraction)))
                # Only write when the number actually moves, to avoid disk churn.
                if value <= reported["value"]:
                    return
                reported["value"] = value

                def mutate(current: JobStatus) -> None:
                    current.progress = value

                try:
                    storage.update_status(job_id, mutate)
                except AppError:
                    pass

            result = transcription.transcribe(
                storage.audio_path(job_id), duration_hint=info.duration, on_progress=on_progress,
                cancel_event=self._cancel_event(job_id),
            )
            self._check_cancelled(job_id)
            self._set_stage(
                job_id, "transcription", "ready", f"{len(result.segments)} segments, language: {result.language}"
            )

            # ---- stage 3: write artifacts
            stage = "artifacts"
            self._set_state(
                job_id, "generating_artifacts", PROGRESS["generating_artifacts"], "Writing transcript files"
            )
            self._set_stage(job_id, "artifacts", "running")
            self._check_cancelled(job_id)
            transcripts.write_all(
                storage.job_dir(job_id),
                result,
                extra={
                    "job_id": job_id,
                    "source_filename": storage.read_status(job_id).filename,
                    "generated_at": storage.utc_now(),
                    "whisper_model": settings.WHISPER_MODEL,
                    "whisper_device": settings.WHISPER_DEVICE,
                    "compute_type": settings.WHISPER_COMPUTE_TYPE,
                    "vad_filter": settings.WHISPER_VAD_FILTER,
                },
            )
            self._set_stage(job_id, "artifacts", "ready", "TXT, SRT and JSON written")
            self._check_cancelled(job_id)

            # ---- done
            def finish(current: JobStatus) -> None:
                if current.state == "cancelled":
                    return
                storage.refresh_artifact_flags(current)
                current.state = "completed"
                current.progress = PROGRESS["completed"]
                current.message = "Transcript ready"
                current.language = result.language
                current.duration_seconds = round(result.duration or info.duration, 2)
                current.model = result.model
                current.error = None
                current.stages.notes.status = "idle"
                current.stages.summary.status = "idle"

            storage.update_status(job_id, finish)
            log.info("job_completed", job_id=job_id, segments=len(result.segments))

        except AppError as exc:
            self._fail(job_id, exc, stage)
        except JobCancelled:
            self._clean_cancelled_artifacts(job_id)
            log.info("job_worker_stopped", job_id=job_id)
        except Exception as exc:  # noqa: BLE001 - never let a thread die silently
            log.error("job_crashed", job_id=job_id, reason=type(exc).__name__)
            self._fail(job_id, ProcessingFailure(), stage)
        finally:
            with self._guard:
                self._cancel_events.pop(job_id, None)

    def _process_youtube(self, job_id: str, url: str, video_id: str) -> None:
        """Fetch a YouTube caption track and write the standard transcript artifacts."""
        stage = "transcription"
        try:
            self._check_cancelled(job_id)
            self._set_state(job_id, "transcribing", PROGRESS["transcribe_start"], "Preparing YouTube transcript")
            self._set_stage(job_id, "transcription", "running", "Finding available transcript data")
            log.info("youtube_caption_fetch_started", job_id=job_id, video_id=video_id)
            captions = fetch_youtube_captions(
                url,
                video_id,
                settings.WHISPER_LANGUAGE or "en",
                cancel_event=self._cancel_event(job_id),
            )
            self._check_cancelled(job_id)
            result = captions.result

            def update_source(current: JobStatus) -> None:
                current.filename = captions.title
                current.duration_seconds = round(result.duration, 2)
                current.language = result.language

            storage.update_status(job_id, update_source)
            self._set_stage(
                job_id,
                "transcription",
                "ready",
                f"Transcript ready, {len(result.segments)} segments",
            )

            stage = "artifacts"
            self._set_state(
                job_id, "generating_artifacts", PROGRESS["generating_artifacts"], "Writing transcript files"
            )
            self._set_stage(job_id, "artifacts", "running")
            self._check_cancelled(job_id)
            transcripts.write_all(
                storage.job_dir(job_id),
                result,
                extra={
                    "job_id": job_id,
                    "source_type": "youtube",
                    "youtube_video_id": video_id,
                    "source_url": url,
                    "caption_source": captions.caption_source,
                    "caption_language": result.language,
                    "generated_at": storage.utc_now(),
                },
            )
            self._set_stage(job_id, "artifacts", "ready", "TXT, SRT and JSON written")
            self._check_cancelled(job_id)

            def finish(current: JobStatus) -> None:
                if current.state == "cancelled":
                    return
                storage.refresh_artifact_flags(current)
                current.state = "completed"
                current.progress = PROGRESS["completed"]
                current.message = "YouTube transcript ready"
                current.language = result.language
                current.duration_seconds = round(result.duration, 2)
                current.model = result.model
                current.error = None
                current.stages.audio.status = "idle"
                current.stages.notes.status = "idle"
                current.stages.summary.status = "idle"

            storage.update_status(job_id, finish)
            log.info("youtube_job_completed", job_id=job_id, video_id=video_id, segments=len(result.segments))
        except AppError as exc:
            self._fail(job_id, exc, stage)
        except JobCancelled:
            self._clean_cancelled_artifacts(job_id)
            log.info("youtube_job_worker_stopped", job_id=job_id, video_id=video_id)
        except Exception as exc:  # noqa: BLE001 - keep worker failures visible in status
            log.error("youtube_job_crashed", job_id=job_id, reason=type(exc).__name__)
            self._fail(job_id, ProcessingFailure("We couldn't create a transcript for this video. Try another public YouTube video."), stage)
        finally:
            with self._guard:
                self._cancel_events.pop(job_id, None)

    # --------------------------------------------------------------- derived
    def request_derived(self, job_id: str, kind: str) -> JobStatus:
        """Queue notes or summary generation for a completed job.

        Requesting a replacement summary or notes document removes the old
        Markdown artifact before generation starts, so only the latest version
        occupies storage.
        """
        if kind not in GENERATORS:
            raise ArtifactNotFound()

        key = (job_id, kind)
        with self._guard:
            if key in self._running_derived:
                raise AlreadyRunning(f"The {kind} for this lecture is already being generated.")

            status = storage.read_status(job_id)
            if status.stages.transcription.status != "ready":
                raise JobNotComplete("The transcript is not ready yet.")

            transcript_json = storage.artifact_path(job_id, "json")
            if not transcript_json.is_file():
                raise ArtifactNotFound("The transcript data for this job is missing.")

            # Regeneration replaces the previous artifact. Remove it before
            # queuing work so stale content cannot appear to be the new result.
            if kind in ("summary", "notes"):
                storage.artifact_path(job_id, kind).unlink(missing_ok=True)

            self._running_derived.add(key)

            def mutate(current: JobStatus) -> None:
                stage = getattr(current.stages, kind)
                stage.status = "running"
                stage.message = "Generating"
                stage.updated_at = storage.utc_now()
                storage.refresh_artifact_flags(current)

            try:
                updated = storage.update_status(job_id, mutate)
                self._derived_executor.submit(self._run_derived, job_id, kind)
            except Exception:
                self._running_derived.discard(key)
                raise
        log.info("derived_requested", job_id=job_id, kind=kind)
        return updated

    def _run_derived(self, job_id: str, kind: str) -> None:
        try:
            status = storage.read_status(job_id)
            result: TranscriptionResult = transcripts.load_transcript_json(
                storage.artifact_path(job_id, "json")
            )
            content = GENERATORS[kind](result, title=status.filename)
            storage.write_text_artifact(job_id, kind, content)

            def done(current: JobStatus) -> None:
                stage = getattr(current.stages, kind)
                stage.status = "ready"
                stage.message = "Ready"
                stage.updated_at = storage.utc_now()
                storage.refresh_artifact_flags(current)
                # A derived stage never downgrades a good transcript.
                current.warnings = [w for w in current.warnings if not w.startswith(f"{kind}:")]

            storage.update_status(job_id, done)
            log.info("derived_completed", job_id=job_id, kind=kind)

        except AppError as exc:
            self._fail_derived(job_id, kind, exc.message)
        except Exception as exc:  # noqa: BLE001
            log.error("derived_crashed", job_id=job_id, kind=kind, reason=type(exc).__name__)
            self._fail_derived(job_id, kind, f"Could not generate the {kind}. Please try again.")
        finally:
            with self._guard:
                self._running_derived.discard((job_id, kind))

    def _fail_derived(self, job_id: str, kind: str, message: str) -> None:
        def mutate(current: JobStatus) -> None:
            stage = getattr(current.stages, kind)
            stage.status = "failed"
            stage.message = message
            stage.updated_at = storage.utc_now()
            warning = f"{kind}: {message}"
            if warning not in current.warnings:
                current.warnings.append(warning)
            # The job stays completed. The transcript is still good.

        try:
            storage.update_status(job_id, mutate)
        except AppError:
            pass
        log.error("derived_failed", job_id=job_id, kind=kind)


job_manager = JobManager()
