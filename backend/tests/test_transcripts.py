"""Formatting must be deterministic and independently testable."""

import json

from app import transcripts


def test_srt_timestamp_format():
    assert transcripts.format_timestamp(0) == "00:00:00,000"
    assert transcripts.format_timestamp(3661.5) == "01:01:01,500"
    assert transcripts.format_timestamp(-5) == "00:00:00,000"


def test_clock_format():
    assert transcripts.format_clock(0) == "0:00"
    assert transcripts.format_clock(61) == "1:01"
    assert transcripts.format_clock(3661) == "1:01:01"


def test_txt_skips_empty_segments_and_stamps_lines(result):
    text = transcripts.render_txt(result)
    assert text.startswith("[0:00] Hello world.")
    assert len(text.strip().splitlines()) == 2  # empty segment dropped


def test_srt_is_valid(result):
    srt = transcripts.render_srt(result)
    blocks = [b for b in srt.strip().split("\n\n") if b.strip()]
    assert len(blocks) == 2
    assert blocks[0].splitlines()[0] == "1"
    assert blocks[1].splitlines()[0] == "2"
    start, end = blocks[1].splitlines()[1].split(" --> ")
    assert start != end, "a zero-length cue would break players"


def test_json_round_trips_with_word_timestamps(tmp_path, result):
    written = transcripts.write_all(tmp_path, result, extra={"job_id": "abc"})
    assert all(path.stat().st_size > 0 for path in written.values())

    payload = json.loads(written["json"].read_text(encoding="utf-8"))
    assert payload["meta"]["job_id"] == "abc"

    reloaded = transcripts.load_transcript_json(written["json"])
    assert reloaded.language == "en"
    assert len(reloaded.segments) == 3
    assert reloaded.segments[0].words[0].word == "Hello"


def test_output_is_stable_across_runs(result):
    assert transcripts.render_srt(result) == transcripts.render_srt(result)
