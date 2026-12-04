"""Faster-Whisper transcription.

The model is loaded lazily on first use and then reused for the lifetime of
the process. This module never imports FastAPI.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

from app.config import settings
from app.errors import JobCancelled, ProcessingFailure
from app.logging import get_logger
from app.schemas import Segment, TranscriptionResult, Word

log = get_logger("transcription")

_model = None
_model_key: tuple[str, str, str] | None = None
_model_lock = threading.Lock()

ProgressCallback = Callable[[float], None]


def _load_model():
    """Load and cache the configured model. Safe to call from any thread."""
    global _model, _model_key
    key = (settings.WHISPER_MODEL, settings.WHISPER_DEVICE, settings.WHISPER_COMPUTE_TYPE)
    with _model_lock:
        if _model is not None and _model_key == key:
            return _model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:  # pragma: no cover - install-time problem
            raise ProcessingFailure(
                "faster-whisper is not installed. Run: pip install -r requirements.txt"
            ) from exc

        started = time.perf_counter()
        log.info(
            "model_loading",
            model=settings.WHISPER_MODEL,
            device=settings.WHISPER_DEVICE,
            compute_type=settings.WHISPER_COMPUTE_TYPE,
        )
        kwargs: dict = {
            "device": settings.WHISPER_DEVICE,
            "compute_type": settings.WHISPER_COMPUTE_TYPE,
        }
        if settings.WHISPER_CPU_THREADS > 0:
            kwargs["cpu_threads"] = settings.WHISPER_CPU_THREADS
        try:
            _model = WhisperModel(settings.WHISPER_MODEL, **kwargs)
        except Exception as exc:  # noqa: BLE001 - download or device failure
            log.error("model_load_failed", reason=type(exc).__name__)
            raise ProcessingFailure(
                "Could not load the transcription model. Check your internet connection for the "
                "first-run download, or set a smaller WHISPER_MODEL in backend/.env."
            ) from exc
        _model_key = key
        log.info("model_loaded", seconds=round(time.perf_counter() - started, 2))
        return _model


def warmup() -> None:
    """Optional: pre-load the model so the first upload is not slower."""
    _load_model()


def transcribe(
    audio_file: Path,
    duration_hint: float = 0.0,
    on_progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> TranscriptionResult:
    """Transcribe normalized audio and return typed segments.

    Progress is derived from real segment end times against total duration, so
    it is an honest measurement rather than an invented number.
    """
    if cancel_event and cancel_event.is_set():
        raise JobCancelled()
    model = _load_model()
    if cancel_event and cancel_event.is_set():
        raise JobCancelled()
    started = time.perf_counter()
    log.info("transcription_started", model=settings.WHISPER_MODEL, file=audio_file.name)

    try:
        raw_segments, info = model.transcribe(
            str(audio_file),
            beam_size=settings.WHISPER_BEAM_SIZE,
            language=settings.whisper_language,
            vad_filter=settings.WHISPER_VAD_FILTER,
            word_timestamps=settings.WHISPER_WORD_TIMESTAMPS,
            # Stops Whisper looping the same phrase during long silences.
            condition_on_previous_text=False,
        )
    except Exception as exc:  # noqa: BLE001
        log.error("transcription_failed", reason=type(exc).__name__)
        raise ProcessingFailure("Transcription failed while reading the audio.") from exc

    total = float(getattr(info, "duration", 0.0) or duration_hint or 0.0)
    segments: list[Segment] = []
    parts: list[str] = []

    try:
        for index, seg in enumerate(raw_segments):
            if cancel_event and cancel_event.is_set():
                raise JobCancelled()
            text = (seg.text or "").strip()
            words: list[Word] = []
            for word in (getattr(seg, "words", None) or []):
                token = (word.word or "").strip()
                if not token:
                    continue
                words.append(Word(start=round(float(word.start), 3), end=round(float(word.end), 3), word=token))
            segments.append(
                Segment(
                    id=index,
                    start=round(float(seg.start), 3),
                    end=round(float(seg.end), 3),
                    text=text,
                    words=words,
                )
            )
            if text:
                parts.append(text)
            if on_progress and total > 0:
                on_progress(min(0.99, float(seg.end) / total))
    except JobCancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - failure mid-generator
        log.error("transcription_stream_failed", reason=type(exc).__name__)
        raise ProcessingFailure("Transcription stopped unexpectedly partway through the audio.") from exc

    if not segments:
        raise ProcessingFailure("No speech was detected in that recording.")

    result = TranscriptionResult(
        language=getattr(info, "language", None),
        language_probability=(
            round(float(info.language_probability), 3)
            if getattr(info, "language_probability", None) is not None
            else None
        ),
        duration=round(total, 3),
        model=settings.WHISPER_MODEL,
        text=" ".join(parts).strip(),
        segments=segments,
    )
    log.info(
        "transcription_completed",
        seconds=round(time.perf_counter() - started, 2),
        segments=len(segments),
        language=result.language,
    )
    return result
