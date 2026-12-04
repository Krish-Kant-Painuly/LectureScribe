"""Caption retrieval for public YouTube videos via yt-dlp.

This deliberately fetches caption tracks only. It does not download video or
audio and does not fall back to local speech recognition when captions cannot
be retrieved.
"""

from __future__ import annotations

import html
import json
import multiprocessing
import re
import threading
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from app.errors import JobCancelled, InvalidYouTubeURL, YouTubeCaptionsUnavailable, YouTubeDownloaderUnavailable
from app.logging import get_logger
from app.schemas import Segment, TranscriptionResult

log = get_logger("youtube")

VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
MAX_CAPTION_BYTES = 15 * 1024 * 1024
FORMAT_PREFERENCE = {"vtt": 0, "srv3": 1, "json3": 2, "srt": 3, "srv2": 4, "srv1": 5, "ttml": 6}
TIMESTAMP_PATTERN = re.compile(
    r"^(?:(?P<hours>\d{1,2}):)?(?P<minutes>\d{2}):(?P<seconds>\d{2})[.,](?P<millis>\d{1,3})$"
)
TAG_PATTERN = re.compile(r"<[^>]*>")


@dataclass(frozen=True)
class YouTubeCaptions:
    result: TranscriptionResult
    title: str
    video_id: str
    caption_source: str


def normalize_youtube_url(value: str) -> tuple[str, str]:
    """Accept a single YouTube video URL and return its canonical URL and ID."""
    try:
        parsed = urlparse(value.strip())
        host = (parsed.hostname or "").lower().rstrip(".")
        if (
            parsed.scheme not in {"http", "https"}
            or host not in ALLOWED_HOSTS
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port is not None
        ):
            raise InvalidYouTubeURL()
    except ValueError as exc:
        raise InvalidYouTubeURL() from exc

    video_id = ""
    if host == "youtu.be":
        video_id = parsed.path.strip("/").split("/", 1)[0]
    elif parsed.path == "/watch":
        video_id = parse_qs(parsed.query).get("v", [""])[0]
    else:
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
            video_id = parts[1]

    if not VIDEO_ID_PATTERN.fullmatch(video_id):
        raise InvalidYouTubeURL()
    return f"https://www.youtube.com/watch?v={video_id}", video_id


def _seconds(value: str) -> float:
    match = TIMESTAMP_PATTERN.match(value.strip())
    if not match:
        raise ValueError("Invalid caption timestamp")
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes"))
    seconds = int(match.group("seconds"))
    millis = int(match.group("millis").ljust(3, "0"))
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def _clean_caption_text(value: str) -> str:
    value = TAG_PATTERN.sub("", value)
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


_CAPTION_WORD = re.compile(r"[\w]+(?:['’][\w]+)*", flags=re.UNICODE)


def _caption_words(text: str) -> list[str]:
    return [match.group(0).casefold().replace("’", "'") for match in _CAPTION_WORD.finditer(text)]


def _same_word_phrase(shorter: str, longer: str) -> bool:
    short_words = _caption_words(shorter)
    long_words = _caption_words(longer)
    if not short_words or len(short_words) > len(long_words):
        return False
    return any(long_words[index:index + len(short_words)] == short_words for index in range(len(long_words) - len(short_words) + 1))


def _clean_rolling_cues(cues: list[tuple[float, float | None, str]]) -> list[tuple[float, float | None, str]]:
    """Remove adjacent YouTube auto-caption holds and repeated cue prefixes.

    YouTube's auto-caption tracks can emit 10 ms transition cues and rolling
    windows that repeat several words from the preceding cue. The cleanup is
    intentionally local and conservative: it never deduplicates text globally,
    and it keeps fully repeated non-transitional cues because speakers may
    intentionally repeat a phrase.
    """
    cleaned: list[tuple[float, float | None, str]] = []
    for index, (start, end, text) in enumerate(cues):
        next_cue = cues[index + 1] if index + 1 < len(cues) else None
        effective_end = end if end is not None and end > start else (next_cue[0] if next_cue else start)
        duration = max(0.0, effective_end - start)

        # Tiny cues in auto tracks often contain a provisional fragment that
        # is repeated in the complete adjacent cue. Drop only when the next
        # cue is nearly adjacent and contains that exact word sequence.
        if (
            duration <= 0.05
            and next_cue is not None
            and next_cue[0] <= effective_end + 0.15
            and _same_word_phrase(text, next_cue[2])
        ):
            continue

        normalized = _clean_caption_text(text)
        if not normalized:
            continue
        cleaned.append((start, end, normalized))

    result: list[tuple[float, float | None, str]] = []
    recent_words: list[str] = []
    previous_end: float | None = None
    for start, end, text in cleaned:
        words = _caption_words(text)
        if not words:
            continue

        # Only compare nearby captions. This protects natural repetition later
        # in the video and limits cleanup to rolling caption windows.
        adjacent = previous_end is not None and start <= previous_end + 0.75
        overlap = 0
        if adjacent and recent_words:
            max_overlap = min(len(words), len(recent_words), 40)
            for count in range(max_overlap, 2, -1):
                if recent_words[-count:] == words[:count]:
                    overlap = count
                    break

        if overlap and overlap < len(words) and overlap >= 3 and overlap / len(words) >= 0.4:
            word_matches = list(_CAPTION_WORD.finditer(text))
            remainder = text[word_matches[overlap - 1].end():].lstrip(" \t,;:-–—")
            remainder_words = _caption_words(remainder)
            # Require new spoken words after the overlap. This avoids turning a
            # repeated short phrase into an empty or misleading transcript row.
            if len(remainder_words) >= 2:
                if end is not None and end > start:
                    start += (end - start) * overlap / len(words)
                text = remainder
                words = remainder_words

        result.append((start, end, text))
        recent_words.extend(words)
        recent_words = recent_words[-80:]
        previous_end = end if end is not None and end > start else start

    return result


def _make_result(
    cues: list[tuple[float, float | None, str]],
    language: str,
    duration: float,
    *,
    rolling_captions: bool = False,
) -> TranscriptionResult:
    if rolling_captions:
        cues = _clean_rolling_cues(cues)

    normalized: list[tuple[float, float, str]] = []
    for start, end, text in cues:
        text = _clean_caption_text(text)
        duplicate_cue = bool(
            normalized
            and text == normalized[-1][2]
            and start == normalized[-1][0]
            and (end or 0.0) == normalized[-1][1]
        )
        if not text or start < 0 or duplicate_cue:
            continue
        normalized.append((max(0.0, start), end if end is not None else 0.0, text))

    segments: list[Segment] = []
    for index, (start, declared_end, text) in enumerate(normalized):
        next_start = normalized[index + 1][0] if index + 1 < len(normalized) else 0.0
        end = declared_end if declared_end > start else next_start
        if end <= start:
            end = start + 2.0
        segments.append(Segment(id=index, start=round(start, 3), end=round(end, 3), text=text))

    if not segments:
        raise YouTubeCaptionsUnavailable()
    actual_duration = max(duration, segments[-1].end)
    return TranscriptionResult(
        language=language.split("-")[0].split("_")[0] or None,
        language_probability=None,
        duration=round(actual_duration, 3),
        model="youtube-captions",
        text=" ".join(segment.text for segment in segments),
        segments=segments,
    )


def _parse_vtt_or_srt(raw: str) -> list[tuple[float, float | None, str]]:
    cues: list[tuple[float, float | None, str]] = []
    timing = re.compile(r"(?P<start>\d{1,2}:)?\d{2}:\d{2}[.,]\d{1,3}\s+-->\s+(?P<end>(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{1,3})")
    for block in re.split(r"\r?\n\s*\r?\n", raw.lstrip("\ufeff")):
        lines = block.splitlines()
        match_index = next((i for i, line in enumerate(lines) if "-->" in line), -1)
        if match_index < 0:
            continue
        match = timing.search(lines[match_index])
        if not match:
            continue
        start_text, end_text = lines[match_index].split("-->", 1)
        end_text = end_text.strip().split()[0]
        try:
            start, end = _seconds(start_text.strip()), _seconds(end_text)
        except ValueError:
            continue
        body = " ".join(lines[match_index + 1:])
        cues.append((start, end, body))
    return cues


def _parse_json3(raw: str) -> list[tuple[float, float | None, str]]:
    payload = json.loads(raw.lstrip("\ufeff"))
    cues: list[tuple[float, float | None, str]] = []
    for event in payload.get("events", []):
        chunks = event.get("segs") or []
        text = "".join(chunk.get("utf8", "") for chunk in chunks)
        start = float(event.get("tStartMs", 0)) / 1000
        duration = event.get("dDurationMs")
        end = start + (float(duration) / 1000 if duration is not None else 0)
        cues.append((start, end, text))
    return cues


def _parse_xml_captions(raw: str) -> list[tuple[float, float | None, str]]:
    root = ET.fromstring(raw.lstrip("\ufeff"))
    cues: list[tuple[float, float | None, str]] = []
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1].lower()
        if tag not in {"text", "p"}:
            continue
        attrs = {key.rsplit("}", 1)[-1].lower(): value for key, value in node.attrib.items()}
        start_value = attrs.get("start", attrs.get("begin", attrs.get("t")))
        if start_value is None:
            continue
        try:
            start = float(start_value) / (1000 if "t" in attrs and "start" not in attrs and "begin" not in attrs else 1)
            if ":" in start_value:
                start = _seconds(start_value)
            duration_value = attrs.get("dur", attrs.get("d"))
            end = None
            if duration_value is not None:
                duration = float(duration_value) / (1000 if "d" in attrs and "dur" not in attrs else 1)
                end = start + duration
        except ValueError:
            continue
        text = "".join(node.itertext())
        cues.append((start, end, text))
    return cues


def parse_caption_track(
    raw: bytes,
    extension: str,
    language: str,
    duration: float,
    *,
    caption_source: str | None = None,
) -> TranscriptionResult:
    """Decode a YouTube caption format into the app's timestamped transcript."""
    try:
        text = raw.decode("utf-8-sig")
        ext = extension.lower().split("-", 1)[0]
        if ext in {"vtt", "srt"}:
            cues = _parse_vtt_or_srt(text)
        elif ext == "json3":
            cues = _parse_json3(text)
        elif ext in {"srv1", "srv2", "srv3", "ttml", "xml"}:
            cues = _parse_xml_captions(text)
        else:
            raise ValueError("Unsupported caption format")
        return _make_result(cues, language, duration, rolling_captions=caption_source == "auto-generated")
    except YouTubeCaptionsUnavailable:
        raise
    except (UnicodeDecodeError, ValueError, TypeError, KeyError, json.JSONDecodeError, ET.ParseError) as exc:
        log.warning("youtube_caption_parse_failed", format=extension, reason=type(exc).__name__)
        raise YouTubeCaptionsUnavailable() from exc


def _choose_caption_track(info: dict, preferred_language: str | None) -> tuple[dict, str, str]:
    groups = [
        ("creator", info.get("subtitles") or {}),
        ("auto-generated", info.get("automatic_captions") or {}),
    ]
    preferred = (preferred_language or "en").lower().replace("_", "-")

    def language_score(language: str) -> tuple[int, str]:
        normalized = language.lower().replace("_", "-")
        if normalized == preferred or normalized.startswith(preferred + "-"):
            score = 0
        elif normalized.split("-", 1)[0] == preferred.split("-", 1)[0]:
            score = 1
        elif normalized == "en" or normalized.startswith("en-") or normalized.startswith("en-"):
            score = 2
        else:
            score = 3
        return score, normalized

    candidates: list[tuple[int, int, str, str, dict]] = []
    for source_order, (source, tracks_by_language) in enumerate(groups):
        for language, formats in tracks_by_language.items():
            if not isinstance(formats, list):
                continue
            usable = [
                track for track in formats
                if isinstance(track, dict) and track.get("url") and track.get("ext") in FORMAT_PREFERENCE
            ]
            if not usable:
                continue
            track = min(usable, key=lambda item: FORMAT_PREFERENCE[item["ext"]])
            candidates.append((*language_score(language), source_order, language, source, track))

    if not candidates:
        raise YouTubeCaptionsUnavailable()
    candidates.sort(key=lambda item: (item[0], item[2], item[1]))
    _, _, _, language, source, track = candidates[0]
    return track, language, source


def _fetch_youtube_captions_direct(
    url: str, video_id: str, preferred_language: str | None = None
) -> YouTubeCaptions:
    """Read one best-matching manual caption track, then auto captions."""
    try:
        from yt_dlp import YoutubeDL
    except ImportError as exc:
        log.error("youtube_downloader_missing")
        raise YouTubeDownloaderUnavailable() from exc

    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 2,
        "extractor_retries": 2,
        "cachedir": False,
    }
    try:
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=False)
            if not isinstance(info, dict) or info.get("_type") == "playlist":
                raise YouTubeCaptionsUnavailable()
            track, language, source = _choose_caption_track(info, preferred_language)
            response = ydl.urlopen(track["url"])
            try:
                raw = response.read(MAX_CAPTION_BYTES + 1)
            finally:
                response.close()
    except YouTubeCaptionsUnavailable:
        raise
    except Exception as exc:  # yt-dlp exposes different network/extractor exception subclasses
        log.warning("youtube_caption_fetch_failed", video_id=video_id, reason=type(exc).__name__)
        raise YouTubeCaptionsUnavailable() from exc

    if len(raw) > MAX_CAPTION_BYTES:
        raise YouTubeCaptionsUnavailable()

    result = parse_caption_track(
        raw,
        track["ext"],
        language,
        float(info.get("duration") or 0.0),
        caption_source=source,
    )
    title = re.sub(r"[\r\n\t]+", " ", str(info.get("title") or "")).strip()
    title = title[:120] or f"YouTube video {video_id}"
    log.info(
        "youtube_captions_retrieved",
        video_id=video_id,
        language=language,
        source=source,
        segments=len(result.segments),
    )
    return YouTubeCaptions(result=result, title=title, video_id=video_id, caption_source=source)


def _caption_fetch_process(connection, url: str, video_id: str, preferred_language: str | None) -> None:
    """Run blocking yt-dlp network calls in a process that can be terminated."""
    try:
        captions = _fetch_youtube_captions_direct(url, video_id, preferred_language)
        connection.send({
            "ok": True,
            "result": captions.result.model_dump(),
            "title": captions.title,
            "video_id": captions.video_id,
            "caption_source": captions.caption_source,
        })
    except YouTubeDownloaderUnavailable:
        connection.send({"ok": False, "error": "downloader_unavailable"})
    except YouTubeCaptionsUnavailable:
        connection.send({"ok": False, "error": "captions_unavailable"})
    except BaseException:
        connection.send({"ok": False, "error": "captions_unavailable"})
    finally:
        connection.close()


def fetch_youtube_captions(
    url: str,
    video_id: str,
    preferred_language: str | None = None,
    cancel_event: threading.Event | None = None,
) -> YouTubeCaptions:
    """Fetch captions; isolate blocking network I/O when cancellation is enabled."""
    if cancel_event is None:
        return _fetch_youtube_captions_direct(url, video_id, preferred_language)
    if cancel_event.is_set():
        raise JobCancelled()

    context = multiprocessing.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(
        target=_caption_fetch_process,
        args=(send, url, video_id, preferred_language),
        name=f"youtube-captions-{video_id}",
    )
    process.start()
    send.close()
    payload = None
    try:
        while process.is_alive():
            if cancel_event.wait(0.1):
                process.terminate()
                process.join(timeout=2)
                if process.is_alive():
                    process.kill()
                    process.join()
                raise JobCancelled()
            if receive.poll():
                payload = receive.recv()
                break
        if payload is None and receive.poll(0.2):
            payload = receive.recv()
        process.join(timeout=1)
    finally:
        receive.close()
        if process.is_alive():
            process.terminate()
            process.join(timeout=2)

    if not payload or not payload.get("ok"):
        if payload and payload.get("error") == "downloader_unavailable":
            raise YouTubeDownloaderUnavailable()
        raise YouTubeCaptionsUnavailable()
    return YouTubeCaptions(
        result=TranscriptionResult.model_validate(payload["result"]),
        title=payload["title"],
        video_id=payload["video_id"],
        caption_source=payload["caption_source"],
    )
