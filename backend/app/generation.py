"""Transcript-grounded summaries and study notes.

The pipeline extracts timestamped evidence from every transcript window first,
then synthesizes a structured final document. Keeping evidence cards between
the source and final prose avoids the information loss of summarizing a long
transcript as one unstructured blob.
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
    "You are a careful teaching assistant creating study material from a recording transcript. "
    "The transcript is the only source of facts. Do not use outside knowledge to fill gaps, even "
    "when a likely answer seems obvious. Never invent names, dates, examples, definitions, causes, "
    "or importance. Correct an ASR error only when the intended term is unambiguous from nearby "
    "transcript; otherwise mark it as unclear. Keep timestamps attached to claims so a student can "
    "check them. Write clean Markdown."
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
        f"Extract a compact evidence card for part {index} of {total}, covering {window.label}.\n"
        "Each source line begins with its timestamp. This is an extraction step, not the final summary.\n\n"
        "Use these headings and include only sections supported by this part:\n"
        "### Topics\nOne topic per bullet, in teaching order, with its timestamp range.\n"
        "### Claims and explanations\nCapture the central claims, definitions, distinctions, steps, formulas, examples, and conclusions. "
        "One idea per bullet. Keep a short exact source phrase in quotation marks in each bullet, then explain only what that phrase supports; end every bullet with its source timestamp like [12:34]. If wording is garbled, mark it unclear rather than guessing.\n"
        "### Terms\nTechnical terms and names with the meaning the speaker gives them, each with a timestamp.\n"
        "### Open or unclear points\nInclude only a point the speaker leaves unresolved or wording that is genuinely unclear.\n\n"
        "Keep names, numbers, negation, comparisons, and cause/effect relationships faithful. Do not infer importance, "
        "fill in missing explanations, or repeat a point just to make the card longer. Skip greetings and filler.\n\n"
        f"TRANSCRIPT PART:\n{window.text}"
    )
    return provider.generate(prompt, system=SYSTEM_PROMPT).strip()


def _map_reduce(result: TranscriptionResult) -> tuple[object, str]:
    """Return (provider, timestamped evidence cards for every source window)."""
    provider = get_provider()
    windows = build_windows(result)
    if not windows:
        return provider, ""

    log.info("generation_map_started", windows=len(windows), provider=provider.name)
    condensed: list[str] = []
    for index, window in enumerate(windows, start=1):
        condensed.append(f"## Evidence card {index} {window.label}\n{_condense(provider, window, index, len(windows))}")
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
        "Create a useful, self-contained lecture summary in Markdown using exactly these headings:\n\n"
        "# Lecture Summary\n"
        "## Overview\nExplain the subject, scope, and central message in 2–4 sentences. Do not claim why it matters unless the speaker says so.\n"
        "## Main Ideas\nOrganize the lecture into 2–6 chronological subheadings. Each subheading includes a [start–end] timestamp range and a concise explanation of the idea and how it connects to the next one.\n"
        "## Key Terms and Concepts\nDefine the important terms as the speaker uses them. Include a timestamp for each.\n"
        "## Examples and Applications\nDescribe the examples or applications actually given. If none are present, write 'No specific example is developed in this recording.'\n"
        "## Key Takeaways\nGive 3–7 non-repeating, high-value points. Cite each with [M:SS]. Use fewer for a very short recording.\n"
        "## Worth Revisiting\nIdentify 1–4 dense, easily confused, or unresolved points supported by the recording. Do not label something examinable unless the speaker does.\n\n"
        "Be informative rather than generic. Explain relationships and contrasts when the evidence supports them. Use no facts beyond the evidence cards. "
        "Retain a short quoted source phrase beside each important claim so it can be checked. Never turn a garbled name or term into a confident guess. "
        "Attach timestamps to each factual paragraph or bullet; use only timestamps present in the cards, not invented ranges. Keep the length proportional to the recording and avoid repeating the same idea across sections.\n\n"
        f"TIMESTAMPED EVIDENCE CARDS:\n{material}"
    )
    log.info("summary_generating", provider=provider.name, chars=len(material), evidence_cards=material.count("## Evidence card"))
    return provider.generate(prompt, system=SYSTEM_PROMPT).strip() + "\n"


def generate_notes(result: TranscriptionResult, title: str = "") -> str:
    provider, material = _map_reduce(result)
    if not material:
        raise ValueError("empty transcript")

    duration = format_clock(result.duration)
    prompt = (
        f"Below is the material from a {duration} lecture recording"
        f"{f' titled: {title}' if title else ''}.\n\n"
        "Create detailed, well-organized study notes in Markdown using these headings:\n\n"
        f"# Lecture Notes: {title or 'Recording'}\n"
        "## At a Glance\nState the central topic and what the recording covers in 2–3 sentences, with timestamps.\n"
        "## Key Terms\nGive a plain-language definition for each technical term or named concept explained in the recording. Cite its timestamp. Do not invent definitions for names the speaker only mentions.\n"
        "## Detailed Notes\nUse chronological topic subheadings with [start–end] timestamps. Capture the explanation in enough detail to revise from: definitions, steps, reasons explicitly stated, distinctions, relationships, examples, formulas, and outcomes. Use nested bullets where they clarify structure.\n"
        "## Examples and Applications\nPreserve the speaker's examples and what each demonstrates. If none are present, say so briefly.\n"
        "## Connections and Distinctions\nRecord explicit comparisons, dependencies, or cause-and-effect relationships. Omit this section's content if the recording makes none.\n"
        "## Takeaways\nList 3–8 concise facts a student should retain, with timestamps and no duplication of whole paragraphs above.\n"
        "## Questions to Check Your Understanding\nWrite 4–8 questions answerable from the recording, scaled to its length. Add a short answer key under '### Answer Key'; every answer must be supported by a timestamp.\n\n"
        "Notes should be more detailed than the summary but never padded. Preserve the sequence of the teaching. Use no facts beyond the evidence cards. Retain a short quoted source phrase beside important claims; do not turn unclear words into confident guesses. Do not add outside explanations, guessed learning objectives, or exam claims. Put a timestamp on every topic heading and each factual bullet or answer.\n\n"
        f"TIMESTAMPED EVIDENCE CARDS:\n{material}"
    )
    log.info("notes_generating", provider=provider.name, chars=len(material), evidence_cards=material.count("## Evidence card"))
    return provider.generate(prompt, system=SYSTEM_PROMPT).strip() + "\n"


GENERATORS = {"summary": generate_summary, "notes": generate_notes}
