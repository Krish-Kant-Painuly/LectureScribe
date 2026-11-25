"""Deterministic transcript formatting.

Pure functions over a TranscriptionResult. Never calls FFmpeg or loads a model,
which is what makes this module trivially unit testable.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

from app.schemas import TranscriptionResult


def format_timestamp(seconds: float, separator: str = ",") -> str:
    """Format seconds as HH:MM:SS,mmm (SRT) or HH:MM:SS.mmm."""
    if seconds < 0:
        seconds = 0.0
    total_ms = int(round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def format_clock(seconds: float) -> str:
    """Short human timestamp: M:SS or H:MM:SS."""
    total = int(round(max(0.0, seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def render_txt(result: TranscriptionResult, timestamps: bool = True) -> str:
    lines: list[str] = []
    for segment in result.segments:
        if not segment.text:
            continue
        if timestamps:
            lines.append(f"[{format_clock(segment.start)}] {segment.text}")
        else:
            lines.append(segment.text)
    body = "\n".join(lines)
    return body + "\n" if body else ""


def render_srt(result: TranscriptionResult) -> str:
    blocks: list[str] = []
    cue = 1
    for segment in result.segments:
        text = segment.text.strip()
        if not text:
            continue
        start = format_timestamp(segment.start)
        # Guarantee a strictly positive cue duration.
        end_seconds = max(segment.end, segment.start + 0.05)
        end = format_timestamp(end_seconds)
        wrapped = "\n".join(textwrap.wrap(text, width=90)) or text
        blocks.append(f"{cue}\n{start} --> {end}\n{wrapped}\n")
        cue += 1
    return "\n".join(blocks)


def render_json(result: TranscriptionResult, extra: dict | None = None) -> str:
    payload = {
        "language": result.language,
        "language_probability": result.language_probability,
        "duration": result.duration,
        "model": result.model,
        "text": result.text,
        "segments": [segment.model_dump() for segment in result.segments],
    }
    if extra:
        payload["meta"] = extra
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def write_all(directory: Path, result: TranscriptionResult, extra: dict | None = None) -> dict[str, Path]:
    """Write TXT, SRT, and JSON into a job directory."""
    directory.mkdir(parents=True, exist_ok=True)
    outputs = {
        "txt": (directory / "transcript.txt", render_txt(result)),
        "srt": (directory / "transcript.srt", render_srt(result)),
        "json": (directory / "transcript.json", render_json(result, extra)),
    }
    written: dict[str, Path] = {}
    for kind, (path, content) in outputs.items():
        path.write_text(content, encoding="utf-8")
        written[kind] = path
    return written


def load_transcript_json(path: Path) -> TranscriptionResult:
    """Rebuild a typed result from transcript.json (used by notes/summary)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return TranscriptionResult.model_validate(
        {
            "language": raw.get("language"),
            "language_probability": raw.get("language_probability"),
            "duration": raw.get("duration") or 0.0,
            "model": raw.get("model") or "",
            "text": raw.get("text") or "",
            "segments": raw.get("segments") or [],
        }
    )
