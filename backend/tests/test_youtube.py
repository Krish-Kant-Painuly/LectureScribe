"""Tests for YouTube URL validation and caption-only job processing."""

from app import storage
from app.schemas import Segment, TranscriptionResult
from app.youtube import YouTubeCaptions, normalize_youtube_url, parse_caption_track


def test_normalize_supported_youtube_links():
    canonical, video_id = normalize_youtube_url("https://youtu.be/dQw4w9WgXcQ?t=42")
    assert canonical == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert video_id == "dQw4w9WgXcQ"

    canonical, video_id = normalize_youtube_url("https://www.youtube.com/shorts/dQw4w9WgXcQ")
    assert canonical == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert video_id == "dQw4w9WgXcQ"


def test_normalize_rejects_non_youtube_hosts():
    import pytest

    from app.errors import InvalidYouTubeURL

    with pytest.raises(InvalidYouTubeURL):
        normalize_youtube_url("https://youtube.com.attacker.example/watch?v=dQw4w9WgXcQ")
    with pytest.raises(InvalidYouTubeURL):
        normalize_youtube_url("http://127.0.0.1/watch?v=dQw4w9WgXcQ")


def test_parse_vtt_caption_track_with_timestamps_and_markup():
    raw = b"""WEBVTT

00:00:00.000 --> 00:00:02.400
<c>Hello</c> &amp; welcome

00:00:02.400 --> 00:00:04.100
This is a test.
"""
    result = parse_caption_track(raw, "vtt", "en", 4.1)
    assert result.model == "youtube-captions"
    assert result.text == "Hello & welcome This is a test."
    assert [(segment.start, segment.end) for segment in result.segments] == [(0.0, 2.4), (2.4, 4.1)]


def test_auto_vtt_removes_tiny_rolling_caption_fragments_and_prefix_overlap():
    raw = b"""WEBVTT

00:00:03.110 --> 00:00:03.120
C++ a statically typed compiled

00:00:03.120 --> 00:00:04.670
C++ a statically typed compiled programming language famous for its

00:00:04.670 --> 00:00:04.680
programming language famous for its

00:00:04.680 --> 00:00:05.910
programming language famous for its widespread use in software

00:00:05.910 --> 00:00:05.920
widespread use in software

00:00:05.920 --> 00:00:07.710
widespread use in software infrastructure and famous for its
"""
    result = parse_caption_track(raw, "vtt", "en", 7.71, caption_source="auto-generated")

    assert [segment.text for segment in result.segments] == [
        "C++ a statically typed compiled programming language famous for its",
        "widespread use in software",
        "infrastructure and famous for its",
    ]
    assert result.segments[0].start == 3.12
    assert 5.3 <= result.segments[1].start <= 5.4
    assert result.text == (
        "C++ a statically typed compiled programming language famous for its "
        "widespread use in software infrastructure and famous for its"
    )


def test_creator_captions_are_not_rolling_deduplicated():
    raw = b"""WEBVTT

00:00:01.000 --> 00:00:02.000
We really mean it.

00:00:02.000 --> 00:00:03.000
We really mean it.
"""
    result = parse_caption_track(raw, "vtt", "en", 3.0, caption_source="creator")

    assert [segment.text for segment in result.segments] == ["We really mean it.", "We really mean it."]


def test_auto_caption_preserves_a_real_repeated_phrase():
    raw = b"""WEBVTT

00:00:01.000 --> 00:00:02.000
I really mean it.

00:00:02.000 --> 00:00:03.000
I really mean it.
"""
    result = parse_caption_track(raw, "vtt", "en", 3.0, caption_source="auto-generated")

    assert [segment.text for segment in result.segments] == ["I really mean it.", "I really mean it."]


def test_auto_json3_removes_a_near_zero_fragment():
    raw = b'''{"events":[
      {"tStartMs":3110,"dDurationMs":10,"segs":[{"utf8":"C++ a statically typed compiled"}]},
      {"tStartMs":3120,"dDurationMs":1550,"segs":[{"utf8":"C++ a statically typed compiled programming language"}]}
    ]}'''
    result = parse_caption_track(raw, "json3", "en", 4.67, caption_source="auto-generated")

    assert len(result.segments) == 1
    assert result.segments[0].text == "C++ a statically typed compiled programming language"


def test_youtube_job_returns_standard_transcript_without_whisper(client, monkeypatch):
    result = TranscriptionResult(
        language="en",
        duration=4.1,
        model="youtube-captions",
        text="Hello from captions.",
        segments=[Segment(id=0, start=0.0, end=4.1, text="Hello from captions.")],
    )
    monkeypatch.setattr(
        "app.jobs.fetch_youtube_captions",
        lambda url, video_id, preferred_language: YouTubeCaptions(
            result=result,
            title="Caption Test Video",
            video_id=video_id,
            caption_source="auto-generated",
        ),
    )
    monkeypatch.setattr(
        "app.jobs.transcription.transcribe",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Whisper should not run")),
    )

    response = client.post("/api/youtube", json={"url": "https://youtu.be/dQw4w9WgXcQ"})
    assert response.status_code == 202
    body = response.json()
    assert body["youtube_video_id"] == "dQw4w9WgXcQ"

    import time

    deadline = time.time() + 10
    while time.time() < deadline:
        status = client.get(f"/api/jobs/{body['job_id']}").json()
        if status["state"] in ("completed", "failed"):
            break
        time.sleep(0.02)

    assert status["state"] == "completed"
    assert status["source_type"] == "youtube"
    assert status["youtube_video_id"] == "dQw4w9WgXcQ"
    assert status["filename"] == "Caption Test Video"
    transcript = client.get(f"/api/jobs/{body['job_id']}/transcript").json()
    assert transcript["text"] == "Hello from captions."
    assert transcript["segments"][0]["start"] == 0.0
    assert any(item["job_id"] == body["job_id"] for item in client.get("/api/jobs").json()["jobs"])


def test_youtube_endpoint_rejects_invalid_url(client):
    response = client.post(
        "/api/youtube", json={"url": "https://example.com/watch?v=dQw4w9WgXcQ"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_YOUTUBE_URL"


def test_job_history_keeps_existing_upload_source_default(job_id):
    status = storage.read_status(job_id)
    assert status.source_type == "upload"
    assert status.youtube_video_id is None
