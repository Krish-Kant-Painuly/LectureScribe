"""Test fixtures.

DATA_DIR is redirected to a temp folder BEFORE the app is imported, so tests
never touch your real data/ directory.
"""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="lecturescribe-tests-"))
os.environ["DATA_DIR"] = str(_TMP / "data")
os.environ["AI_PROVIDER"] = "gemini"
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["MAX_UPLOAD_SIZE_BYTES"] = "1048576"  # 1 MiB, so limits are testable

import pytest  # noqa: E402

from app import storage  # noqa: E402
from app.schemas import JobStatus, Segment, TranscriptionResult, Word  # noqa: E402


@pytest.fixture(autouse=True)
def _roots():
    storage.ensure_roots()
    yield


@pytest.fixture
def job_id():
    new_id = storage.new_job_id()
    storage.job_dir(new_id, create=True)
    now = storage.utc_now()
    storage.write_status(
        JobStatus(job_id=new_id, created_at=now, updated_at=now, filename="lecture.mp4", media_ext=".mp4")
    )
    return new_id


@pytest.fixture
def result():
    return TranscriptionResult(
        language="en",
        duration=90.0,
        model="small",
        text="Hello world. Caching explained.",
        segments=[
            Segment(
                id=0, start=0.0, end=3.2, text="Hello world.",
                words=[Word(start=0.0, end=0.6, word="Hello"), Word(start=0.6, end=1.1, word="world.")],
            ),
            Segment(id=1, start=3.2, end=3.2, text="Caching explained."),
            Segment(id=2, start=61.0, end=64.0, text=""),
        ],
    )


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
