"""Path safety and the status.json contract."""

import io

import pytest

from app import storage
from app.errors import InvalidJobId, JobNotFound, UploadTooLarge
from app.schemas import STATUS_VERSION


def test_job_ids_are_random_and_safe():
    ids = {storage.new_job_id() for _ in range(200)}
    assert len(ids) == 200
    assert all(storage.JOB_ID_PATTERN.match(value) for value in ids)


@pytest.mark.parametrize(
    "bad",
    ["", "..", "../etc", "a/b", "UPPERCASE1234567890abcdef12345678", "short", "../" * 4 + "windows", "x" * 33],
)
def test_traversal_and_malformed_ids_rejected(bad):
    with pytest.raises((InvalidJobId, JobNotFound)):
        storage.job_dir(bad)


def test_unknown_job_raises_not_found():
    with pytest.raises(JobNotFound):
        storage.read_status(storage.new_job_id())


def test_status_round_trip_and_version(job_id):
    status = storage.read_status(job_id)
    assert status.job_id == job_id
    assert status.version == STATUS_VERSION
    assert status.state == "queued"


def test_atomic_write_leaves_no_temp_files(job_id):
    for index in range(15):
        storage.update_status(job_id, lambda s, i=index: setattr(s, "progress", i))
    leftovers = [p.name for p in storage.job_dir(job_id).iterdir() if p.suffix == ".tmp" or p.name.startswith(".status-")]
    assert not leftovers
    assert storage.read_status(job_id).progress == 14


def test_nested_stage_survives_update(job_id):
    storage.update_status(job_id, lambda s: setattr(s.stages.transcription, "status", "ready"))
    assert storage.read_status(job_id).stages.transcription.status == "ready"


def test_upload_enforces_size_limit_and_cleans_up(job_id):
    oversized = io.BytesIO(b"a" * (2 * 1024 * 1024))  # 2 MiB vs 1 MiB test limit
    with pytest.raises(UploadTooLarge):
        storage.save_upload(job_id, oversized, ".mp4")
    assert not (storage.job_dir(job_id) / "original.mp4").exists(), "partial upload left behind"


def test_upload_saves_and_reports_size(job_id):
    payload = b"x" * 4096
    path, size = storage.save_upload(job_id, io.BytesIO(payload), ".mp3")
    assert size == len(payload)
    assert path.read_bytes() == payload
    assert storage.media_path(job_id) == path


def test_download_allow_list_blocks_arbitrary_names(job_id):
    from app.errors import ArtifactNotFound

    for kind in ("txt", "srt", "json", "notes", "summary"):
        assert storage.artifact_path(job_id, kind).parent == storage.job_dir(job_id)
    for bad in ("../../.env", "status", "passwd", "audio.wav"):
        with pytest.raises(ArtifactNotFound):
            storage.artifact_path(job_id, bad)


def test_artifact_flags_reflect_disk(job_id):
    status = storage.read_status(job_id)
    storage.refresh_artifact_flags(status)
    assert status.artifacts.txt is False
    assert status.artifacts.transcript_json is False

    storage.write_text_artifact(job_id, "txt", "hello")
    storage.refresh_artifact_flags(status)
    assert status.artifacts.txt is True


def test_status_keeps_json_artifact_key_on_disk(job_id):
    status = storage.read_status(job_id)
    status.artifacts.transcript_json = True
    storage.write_status(status)

    stored = storage.status_path(job_id).read_text(encoding="utf-8")
    assert '"json": true' in stored
    assert '"transcript_json"' not in stored
    restored = storage.read_status(job_id)
    assert restored.artifacts.transcript_json is True
    assert restored.model_dump(by_alias=True)["artifacts"]["json"] is True


def test_filename_is_only_used_for_its_extension():
    assert storage.normalize_extension("../../evil.MP4") == ".mp4"
    assert storage.normalize_extension("no-extension") == ""
