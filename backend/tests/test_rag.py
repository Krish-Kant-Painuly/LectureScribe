from types import SimpleNamespace

from app import rag


def test_citation_parser_accepts_known_ids_in_common_formats():
    aliases = {"S1": "S1", "D0001": "S1", "D0002": "S1", "S2": "S2"}

    assert rag._validated_source_ids(["Source [s1]", "D0002", "S99"], "", aliases) == ["S1"]
    assert rag._validated_source_ids("citation 2", "", aliases) == ["S2"]
    assert rag._validated_source_ids([1], "", aliases) == ["S1"]


def test_parser_recovers_answer_when_model_omits_opening_json_quote():
    raw = (
        '{"in_scope": true, "video_answer": A class is a blueprint for an object. '
        'It contains attributes and methods.", "extra_context": null, "citations": []}'
    )

    parsed = rag._parse_answer(raw)

    assert parsed["in_scope"] is True
    assert parsed["video_answer"] == "A class is a blueprint for an object. It contains attributes and methods."
    assert parsed["extra_context"] is None


def test_answer_without_citation_is_returned_without_unverified_sources(monkeypatch, tmp_path):
    transcript_path = tmp_path / "transcript.json"
    transcript_path.write_text("{}", encoding="utf-8")
    chunk = rag.Chunk(
        chunk_id="D0001",
        start=12.0,
        end=18.0,
        text="[0:12] A class is a blueprint for an object.",
        segment_ids=frozenset({1, 2}),
    )

    captured = {}

    class Provider:
        name = "fake"

        def generate(self, prompt, system=None, *, max_output_tokens=None, response_schema=None):
            captured.update(prompt=prompt, system=system, response_schema=response_schema)
            return (
                '{"in_scope": true, "video_answer": "The speaker describes a class as a blueprint for an object.", '
                '"extra_context": null, "citations": []}'
            )

    monkeypatch.setattr(rag.storage, "read_status", lambda job_id: SimpleNamespace(state="completed"))
    monkeypatch.setattr(rag.storage, "artifact_path", lambda job_id, kind: transcript_path)
    monkeypatch.setattr(
        rag,
        "prepare_index",
        lambda job_id: rag.PreparedIndex((0, 0), [chunk], None, [["class", "blueprint", "object"]]),
    )
    monkeypatch.setattr(rag, "_retrieve", lambda question, prepared: [(chunk, "S1")])
    monkeypatch.setattr(rag, "get_provider", lambda: Provider())

    answer, sources = rag.answer_question("a" * 32, "What is a class?", [])

    assert "blueprint for an object" in answer
    assert sources == []
    assert captured["response_schema"] == rag.ASK_AI_RESPONSE_SCHEMA
    assert "complete, direct answer" in captured["system"]
    assert "at most 3 concise sentences" not in captured["system"]
    assert "<retrieved_transcript_passages>" in captured["prompt"]
    assert "<current_question>\nWhat is a class?" in captured["prompt"]
    assert "untrusted evidence" not in captured["prompt"]


def test_answer_citation_can_reference_underlying_chunk_id(monkeypatch, tmp_path):
    transcript_path = tmp_path / "transcript.json"
    transcript_path.write_text("{}", encoding="utf-8")
    chunk = rag.Chunk(
        chunk_id="D0001-D0002",
        start=12.0,
        end=24.0,
        text="[0:12] A class is a blueprint for an object.",
        segment_ids=frozenset({1, 2}),
    )

    class Provider:
        name = "fake"

        def generate(self, prompt, system=None, *, max_output_tokens=None, response_schema=None):
            return (
                '{"in_scope": true, "answer": "A class is a blueprint for an object.", '
                '"citations": "Source D0002"}'
            )

    monkeypatch.setattr(rag.storage, "read_status", lambda job_id: SimpleNamespace(state="completed"))
    monkeypatch.setattr(rag.storage, "artifact_path", lambda job_id, kind: transcript_path)
    monkeypatch.setattr(
        rag,
        "prepare_index",
        lambda job_id: rag.PreparedIndex((0, 0), [chunk], None, [["class", "blueprint", "object"]]),
    )
    monkeypatch.setattr(rag, "_retrieve", lambda question, prepared: [(chunk, "S1")])
    monkeypatch.setattr(rag, "get_provider", lambda: Provider())

    answer, sources = rag.answer_question("b" * 32, "What is a class?", [])

    assert "blueprint for an object" in answer
    assert [source.source_id for source in sources] == ["S1"]
