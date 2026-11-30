"""Chunking and prompt assembly.

We assert on structure and provider behaviour, never on generated prose:
LLM output is not deterministic and testing it would be theatre.
"""

import pytest

from app import ai, generation
from app.errors import AIFailure, AIUnavailable
from app.schemas import Segment, TranscriptionResult


def _long_transcript(count=60):
    return TranscriptionResult(
        language="en",
        duration=count * 5.0,
        model="small",
        segments=[
            Segment(id=i, start=i * 5.0, end=i * 5.0 + 5.0, text=f"Sentence number {i} about entropy.")
            for i in range(count)
        ],
    )


class FakeProvider(ai.AIProvider):
    name = "fake"

    def __init__(self, reply="## Overview\nok", error=None):
        self.reply, self.error, self.prompts = reply, error, []

    def generate(self, prompt, system=None):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.reply


def test_windows_split_long_transcripts():
    windows = generation.build_windows(_long_transcript(), max_chars=400)
    assert len(windows) > 1
    assert all(w.text for w in windows)


def test_chunking_loses_no_text():
    windows = generation.build_windows(_long_transcript(), max_chars=400)
    assert sum(w.text.count("Sentence number") for w in windows) == 60


def test_windows_are_timestamp_labelled():
    windows = generation.build_windows(_long_transcript(), max_chars=400)
    assert windows[0].label.startswith("[0:00")
    assert windows[0].start <= windows[0].end


def test_short_transcript_extracts_evidence_before_synthesis(monkeypatch):
    provider = FakeProvider()
    monkeypatch.setattr(generation, "get_provider", lambda: provider)
    short = TranscriptionResult(
        language="en", duration=20.0, model="small",
        segments=[Segment(id=0, start=0.0, end=20.0, text="A short lecture about caching.")],
    )
    generation.generate_summary(short)
    assert len(provider.prompts) == 2, "even a short transcript should pass through evidence extraction before synthesis"
    assert "### Claims and explanations" in provider.prompts[0]
    assert "exact source phrase" in provider.prompts[0]
    assert "## Main Ideas" in provider.prompts[1]


def test_long_transcript_maps_then_reduces(monkeypatch):
    provider = FakeProvider()
    monkeypatch.setattr(generation, "get_provider", lambda: provider)
    monkeypatch.setattr(generation.settings, "AI_CHUNK_CHARS", 400, raising=False)

    windows = generation.build_windows(_long_transcript(), max_chars=400)
    generation.generate_notes(_long_transcript())
    assert len(provider.prompts) == len(windows) + 1


def test_notes_prompt_demands_glossary_and_timestamps(monkeypatch):
    provider = FakeProvider()
    monkeypatch.setattr(generation, "get_provider", lambda: provider)
    short = TranscriptionResult(
        language="en", duration=10.0, model="small",
        segments=[Segment(id=0, start=0.0, end=10.0, text="Entropy is a measure of disorder.")],
    )
    generation.generate_notes(short)
    prompt = provider.prompts[-1]
    assert "Key Terms" in prompt
    assert "Detailed Notes" in prompt
    assert "Answer Key" in prompt
    assert "timestamp" in prompt.lower()
    assert "Do not invent" in prompt


def test_summary_prompt_has_distinct_revision_sections(monkeypatch):
    provider = FakeProvider()
    monkeypatch.setattr(generation, "get_provider", lambda: provider)
    short = TranscriptionResult(
        language="en", duration=10.0, model="small",
        segments=[Segment(id=0, start=0.0, end=10.0, text="Entropy is a measure of disorder.")],
    )

    generation.generate_summary(short, title="Entropy")
    prompt = provider.prompts[-1]
    for heading in ("Overview", "Main Ideas", "Key Terms and Concepts", "Examples and Applications", "Key Takeaways", "Worth Revisiting"):
        assert heading in prompt
    assert "TIMESTAMPED EVIDENCE CARDS" in prompt
    assert "garbled name or term" in prompt


def test_provider_errors_propagate(monkeypatch):
    monkeypatch.setattr(generation, "get_provider", lambda: FakeProvider(error=AIFailure("boom")))
    short = TranscriptionResult(
        language="en", duration=5.0, model="small",
        segments=[Segment(id=0, start=0.0, end=5.0, text="Hi.")],
    )
    with pytest.raises(AIFailure):
        generation.generate_summary(short)


def test_missing_api_key_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(ai.settings, "GEMINI_API_KEY", "", raising=False)
    with pytest.raises(AIUnavailable):
        ai.GeminiProvider()


def test_gemini_sends_key_in_header_not_url(monkeypatch):
    captured = {}

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {"candidates": [{"content": {"parts": [{"text": "hello"}]}}]}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured.update(url=url, headers=headers)
        return FakeResponse()

    monkeypatch.setattr(ai.settings, "GEMINI_API_KEY", "secret", raising=False)
    monkeypatch.setattr(ai.httpx, "post", fake_post)

    assert ai.GeminiProvider().generate("hi") == "hello"
    assert captured["headers"]["x-goog-api-key"] == "secret"
    assert "secret" not in captured["url"], "never leak the key in a URL"
