"""FFmpeg audio extraction and probing.

Knows nothing about HTTP, jobs, or the frontend.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.config import settings
from app.errors import DependencyUnavailable, ProcessingFailure
from app.logging import get_logger

log = get_logger("audio")


@dataclass(frozen=True)
class AudioInfo:
    path: Path
    duration: float
    sample_rate: int
    channels: int


def _resolve(binary: str) -> str | None:
    return shutil.which(binary)


def ffmpeg_available() -> bool:
    return _resolve(settings.FFMPEG_BINARY) is not None and _resolve(settings.FFPROBE_BINARY) is not None


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise DependencyUnavailable() from exc
    except subprocess.TimeoutExpired as exc:
        raise ProcessingFailure("Audio extraction timed out. Try a shorter recording.") from exc


def probe_duration(media: Path) -> float:
    """Return media duration in seconds, or 0.0 when it cannot be determined."""
    if _resolve(settings.FFPROBE_BINARY) is None:
        raise DependencyUnavailable()
    command = [
        settings.FFPROBE_BINARY,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(media),
    ]
    result = _run(command, timeout=120)
    raw = (result.stdout or "").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def extract_audio(media: Path, destination: Path) -> AudioInfo:
    """Normalize any supported media into mono 16 kHz PCM WAV.

    Removes partial output on failure and reports a user-actionable message.
    """
    if _resolve(settings.FFMPEG_BINARY) is None:
        raise DependencyUnavailable()
    if not media.is_file():
        raise ProcessingFailure("The uploaded media file is missing.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        settings.FFMPEG_BINARY,
        "-hide_banner",
        "-loglevel", "error",
        "-nostdin",
        "-y",
        "-i", str(media),
        "-vn",
        "-ac", str(settings.AUDIO_CHANNELS),
        "-ar", str(settings.AUDIO_SAMPLE_RATE),
        "-acodec", "pcm_s16le",
        str(destination),
    ]

    log.info("ffmpeg_started", target=destination.name)
    result = _run(command, timeout=settings.FFMPEG_TIMEOUT_SECONDS)

    if result.returncode != 0 or not destination.is_file() or destination.stat().st_size == 0:
        destination.unlink(missing_ok=True)
        stderr_tail = (result.stderr or "").strip().splitlines()[-3:]
        log.error("ffmpeg_failed", returncode=result.returncode, stderr=" | ".join(stderr_tail))
        raise ProcessingFailure(
            "Could not read audio from that file. It may be corrupt or have no audio track."
        )

    duration = probe_duration(destination)
    log.info("ffmpeg_completed", duration_seconds=round(duration, 2), bytes=destination.stat().st_size)
    return AudioInfo(
        path=destination,
        duration=duration,
        sample_rate=settings.AUDIO_SAMPLE_RATE,
        channels=settings.AUDIO_CHANNELS,
    )
