"""HTTP contract tests. Whisper and FFmpeg are mocked."""

import io
import time

import pytest

from app import audio, storage, transcription
from app.schemas import Segment, TranscriptionResult, Word


@pytest.fixture
def fake_pipeline(monkeypatch):
    """Replace FFmpeg and Whisper so the pipeline runs in milliseconds."""

    def fake_extract(media, destination):
        destination.write_bytes(b"RIFF" + b"\x00" * 2048)
        return audio.AudioInfo(path=destination, duration=42.0, sample_rate=16000, channels=1)

    def fake_transcribe(path, duration_hint=0.0, on_progress=None):
        if on_progress:
            on_progress(0.5)
            on_progress(1.0)
        return TranscriptionResult(
            language="en", duration=42.0, model="small", text="Mocked lecture.",
            segments=[
                Segment(id=0, start=0.0, end=2.0, text="Mocked lecture.",
                        words=[Word(start=0.0, end=0.5, word="Mocked")]),
            ],
        )

    monkeypatch.setattr("app.jobs.audio.extract_audio", fake_extract)
    monkeypatch.setattr("app.jobs.audio.ffmpeg_available", lambda: True)
    monkeypatch.setattr("app.jobs.transcription.transcribe", fake_transcribe)
    return fake_transcribe


def _wait(client, job_id, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/jobs/{job_id}").json()
        if body["state"] in ("completed", "failed"):
            return body
        time.sleep(0.05)
    raise AssertionError("job did not finish in time")


def _upload(client, name="lecture.mp4", payload=b"fake video bytes"):
    return client.post("/api/upload", files={"file": (name, io.BytesIO(payload), "video/mp4")})


# ------------------------------------------------------------------- health
def test_health_needs_no_model(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "whisper_model" in body and "ffmpeg" in body


# ------------------------------------------------------------------- upload
def test_upload_returns_202_immediately(client, fake_pipeline):
    response = _upload(client)
    assert response.status_code == 202
    body = response.json()
    assert body["state"] == "queued"
    assert storage.JOB_ID_PATTERN.match(body["job_id"])


def test_unsupported_extension_rejected(client):
    response = client.post("/api/upload", files={"file": ("notes.exe", io.BytesIO(b"x"), "application/octet-stream")})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_UPLOAD"


def test_oversized_upload_rejected(client):
    response = _upload(client, payload=b"a" * (2 * 1024 * 1024))  # limit is 1 MiB in tests
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "UPLOAD_TOO_LARGE"


def test_missing_file_is_a_validation_error(client):
    assert client.post("/api/upload").status_code == 422


# ---------------------------------------------------------------- job status
def test_invalid_job_id_rejected(client):
    response = client.get("/api/jobs/..%2F..%2Fetc")
    assert response.status_code in (400, 404)


def test_unknown_job_returns_404(client):
    response = client.get(f"/api/jobs/{storage.new_job_id()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "JOB_NOT_FOUND"


def test_full_pipeline_completes(client, fake_pipeline):
    job_id = _upload(client).json()["job_id"]
    body = _wait(client, job_id)

    assert body["state"] == "completed"
    assert body["progress"] == 100
    assert body["language"] == "en"
    assert body["artifacts"]["txt"] and body["artifacts"]["srt"] and body["artifacts"]["json"]
    assert all(body["stages"][s]["status"] == "ready" for s in ("audio", "transcription", "artifacts"))
    assert body["stages"]["notes"]["status"] == "idle"


def test_transcript_preview_returns_segments(client, fake_pipeline):
    job_id = _upload(client).json()["job_id"]
    _wait(client, job_id)
    body = client.get(f"/api/jobs/{job_id}/transcript").json()
    assert body["segments"][0]["words"][0]["word"] == "Mocked"


def test_history_lists_the_job(client, fake_pipeline):
    job_id = _upload(client).json()["job_id"]
    _wait(client, job_id)
    assert any(item["job_id"] == job_id for item in client.get("/api/jobs").json()["jobs"])


# ----------------------------------------------------------------- downloads
def test_downloads_work_after_completion(client, fake_pipeline):
    job_id = _upload(client, name="Week 3 Caching.mp4").json()["job_id"]
    _wait(client, job_id)

    for kind in ("txt", "srt", "json"):
        response = client.get(f"/api/jobs/{job_id}/download/{kind}")
        assert response.status_code == 200, kind
        assert len(response.content) > 0
        assert "attachment" in response.headers["content-disposition"]


def test_download_before_completion_returns_409(client, monkeypatch):
    # No fake pipeline: the job will sit in queued/extracting.
    monkeypatch.setattr("app.jobs.audio.extract_audio", lambda *a, **k: time.sleep(5))
    job_id = _upload(client).json()["job_id"]
    response = client.get(f"/api/jobs/{job_id}/download/txt")
    assert response.status_code in (409, 404)


def test_arbitrary_download_names_rejected(client, fake_pipeline):
    job_id = _upload(client).json()["job_id"]
    _wait(client, job_id)
    for bad in ("passwd", "status", "audio"):
        assert client.get(f"/api/jobs/{job_id}/download/{bad}").status_code == 404


def test_media_endpoint_supports_range(client, fake_pipeline):
    payload = b"0123456789" * 100
    job_id = _upload(client, payload=payload).json()["job_id"]
    _wait(client, job_id)

    full = client.get(f"/api/jobs/{job_id}/media")
    assert full.status_code == 200
    assert full.headers["accept-ranges"] == "bytes"

    partial = client.get(f"/api/jobs/{job_id}/media", headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206
    assert partial.content == b"0123456789"
    assert partial.headers["content-range"] == f"bytes 0-9/{len(payload)}"


# ----------------------------------------------------------------- ai stages
def test_generate_before_transcript_is_409(client):
    job_id = _upload(client).json()["job_id"]
    response = client.post(f"/api/jobs/{job_id}/generate/notes")
    assert response.status_code in (409, 404)


def test_unknown_generation_kind_rejected(client, fake_pipeline):
    job_id = _upload(client).json()["job_id"]
    _wait(client, job_id)
    assert client.post(f"/api/jobs/{job_id}/generate/flashcards").status_code == 404


def test_notes_generation_succeeds(client, fake_pipeline, monkeypatch):
    monkeypatch.setattr("app.generation.get_provider", lambda: _StubProvider("# Notes\n- caching [0:02]"))
    job_id = _upload(client).json()["job_id"]
    _wait(client, job_id)

    assert client.post(f"/api/jobs/{job_id}/generate/notes").status_code == 202

    deadline = time.time() + 20
    while time.time() < deadline:
        body = client.get(f"/api/jobs/{job_id}").json()
        if body["stages"]["notes"]["status"] in ("ready", "failed"):
            break
        time.sleep(0.05)

    assert body["stages"]["notes"]["status"] == "ready"
    assert body["artifacts"]["notes"] is True
    content = client.get(f"/api/jobs/{job_id}/content/notes").json()["content"]
    assert content.startswith("# Notes")
    assert client.get(f"/api/jobs/{job_id}/download/notes").status_code == 200


def test_failed_ai_stage_does_not_fail_the_job(client, fake_pipeline, monkeypatch):
    """The whole point of the per-stage status map."""
    from app.errors import AIFailure

    monkeypatch.setattr("app.generation.get_provider", lambda: _StubProvider(error=AIFailure("provider down")))
    job_id = _upload(client).json()["job_id"]
    _wait(client, job_id)

    client.post(f"/api/jobs/{job_id}/generate/summary")

    deadline = time.time() + 20
    while time.time() < deadline:
        body = client.get(f"/api/jobs/{job_id}").json()
        if body["stages"]["summary"]["status"] in ("ready", "failed"):
            break
        time.sleep(0.05)

    assert body["stages"]["summary"]["status"] == "failed"
    assert body["state"] == "completed", "a failed summary must never destroy a good transcript"
    assert body["artifacts"]["txt"] is True
    assert any(w.startswith("summary:") for w in body["warnings"])


class _StubProvider:
    name = "stub"

    def __init__(self, reply="ok", error=None):
        self.reply, self.error = reply, error

    def generate(self, prompt, system=None):
        if self.error:
            raise self.error
        return self.reply
