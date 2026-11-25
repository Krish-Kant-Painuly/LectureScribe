"""Notes and summary generation from an existing transcript.

These run on demand, after transcription, and consume transcript.json only.
They never touch FFmpeg or Whisper. A failure here is a warning on the job,
not a lost transcript.

Long lectures are handled with a map-reduce pass: the transcript is split into
timestamped windows, each window is condensed, then the condensed pieces are
combined into the final document. Every bullet keeps a [M:SS] citation so a
claim can always be traced back to the recording.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.ai import get_provider
from app.config import settings
from app.logging import get_logger
from app.schemas import TranscriptionResult
from app.transcripts import format_clock

log = get_logger("generation")

SYSTEM_PROMPT = (
    "You are an expert teaching assistant who turns lecture transcripts into study material "
    "for university students. You are precise and you never invent facts. If the transcript "
    "does not cover something, you leave it out. Machine transcripts contain small "
    "recognition errors; silently correct obvious ones (misheard technical terms, names) "
    "but never change the meaning. Always write in clean Markdown."
)


@dataclass(frozen=True)
class Window:
    start: float
    end: float
    text: str

    @property
    def label(self) -> str:
        return f"[{format_clock(self.start)} - {format_clock(self.end)}]"


def build_windows(result: TranscriptionResult, max_chars: int | None = None) -> list[Window]:
    """Split a transcript into timestamped windows on segment boundaries."""
    limit = max_chars or settings.AI_CHUNK_CHARS
    windows: list[Window] = []
    buffer: list[str] = []
    size = 0
    start: float | None = None
    end = 0.0

    for segment in result.segments:
        text = (segment.text or "").strip()
        if not text:
            continue
        if start is None:
            start = segment.start
        stamped = f"({format_clock(segment.start)}) {text}"
        if size + len(stamped) > limit and buffer:
            windows.append(Window(start=start or 0.0, end=end, text="\n".join(buffer)))
            buffer, size, start = [], 0, segment.start
        buffer.append(stamped)
        size += len(stamped) + 1
        end = segment.end

    if buffer:
        windows.append(Window(start=start or 0.0, end=end, text="\n".join(buffer)))
    return windows


def _condense(provider, window: Window, index: int, total: int) -> str:
    prompt = (
        f"This is part {index} of {total} of a lecture transcript, covering {window.label}.\n"
        "Each line begins with its timestamp in the recording.\n\n"
        "Pull out the substance of this part as tight Markdown bullets:\n"
        "- every key concept, definition, formula, example, and stated conclusion\n"
        "- anything the lecturer flags as important, examinable, or a common mistake\n"
        "- end each bullet with its timestamp like [12:34]\n"
        "Skip greetings, admin chatter, and filler. Output bullets only, no preamble.\n\n"
        f"TRANSCRIPT PART:\n{window.text}"
    )
    return provider.generate(prompt, system=SYSTEM_PROMPT).strip()


def _map_reduce(result: TranscriptionResult) -> tuple[object, str]:
    """Return (provider, condensed transcript material)."""
    provider = get_provider()
    windows = build_windows(result)
    if not windows:
        return provider, ""

    if len(windows) == 1:
        return provider, windows[0].text

    log.info("generation_map_started", windows=len(windows), provider=provider.name)
    condensed: list[str] = []
    for index, window in enumerate(windows, start=1):
        condensed.append(f"### Part {index} {window.label}\n{_condense(provider, window, index, len(windows))}")
    log.info("generation_map_completed", windows=len(windows))
    return provider, "\n\n".join(condensed)


def generate_summary(result: TranscriptionResult, title: str = "") -> str:
    provider, material = _map_reduce(result)
    if not material:
        raise ValueError("empty transcript")

    duration = format_clock(result.duration)
    prompt = (
        f"Below is the material from a {duration} lecture recording"
        f"{f' titled: {title}' if title else ''}.\n\n"
        "Write a summary in Markdown with exactly these sections:\n\n"
        "## Overview\n"
        "Two or three sentences on what this lecture covers and why it matters.\n\n"
        "## Key Takeaways\n"
        "Five to eight bullets, the things a student must remember. Each ends with a [M:SS] timestamp.\n\n"
        "## Topics Covered\n"
        "The main topics in the order taught, each with its timestamp range.\n\n"
        "## Worth Revisiting\n"
        "Two to four points that are dense, easy to misunderstand, or flagged as examinable.\n\n"
        "Be specific. Use the lecturer's own terminology. Do not invent anything.\n\n"
        f"MATERIAL:\n{material}"
    )
    log.info("summary_generating", provider=provider.name, chars=len(material))
    return provider.generate(prompt, system=SYSTEM_PROMPT).strip() + "\n"


def generate_notes(result: TranscriptionResult, title: str = "") -> str:
    provider, material = _map_reduce(result)
    if not material:
        raise ValueError("empty transcript")

    duration = format_clock(result.duration)
    prompt = (
        f"Below is the material from a {duration} lecture recording"
        f"{f' titled: {title}' if title else ''}.\n\n"
        "Write the study notes a strong student would take, in Markdown. Requirements:\n\n"
        "- Open with a one-line summary of the lecture.\n"
        "- Then '## Key Terms': a short glossary of technical terms, jargon, and named concepts, "
        "each with a one-line plain-English definition. This is the most valuable section, be thorough.\n"
        "- Then the body, organised under '## ' headings by topic in teaching order. Use nested "
        "bullets, keep formulas in backticks, keep worked examples with their steps intact.\n"
        "- Every heading and every important bullet ends with a [M:SS] timestamp so it can be "
        "checked against the recording.\n"
        "- Close with '## Questions to Test Yourself': six to ten short questions answerable from "
        "this lecture.\n\n"
        "Notes should be genuinely useful for revision: complete but not padded. Do not invent "
        "content that is not in the material.\n\n"
        f"MATERIAL:\n{material}"
    )
    log.info("notes_generating", provider=provider.name, chars=len(material))
    return provider.generate(prompt, system=SYSTEM_PROMPT).strip() + "\n"


GENERATORS = {"summary": generate_summary, "notes": generate_notes}
