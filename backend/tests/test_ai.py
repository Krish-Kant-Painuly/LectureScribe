from app import ai
from app.config import settings


def test_gemini_hydrogen_request_uses_schema_and_low_thinking(monkeypatch):
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
    }
    captured = {}

    class Response:
        status_code = 200
        headers = {}

        @staticmethod
        def json():
            return {"candidates": [{"content": {"parts": [{"text": '{"answer":"ok"}'}]}}]}

    def fake_post(url, *, json, headers, timeout):
        captured.update(url=url, payload=json, headers=headers, timeout=timeout)
        return Response()

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-4-hydrogen")
    monkeypatch.setattr(settings, "ASK_AI_MAX_OUTPUT_TOKENS", 320)
    monkeypatch.setattr(ai.httpx, "post", fake_post)

    provider = ai.GeminiProvider()
    result = provider.generate("question and context", system="stable rules", max_output_tokens=320, response_schema=schema)

    assert result == '{"answer":"ok"}'
    config = captured["payload"]["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == schema
    assert config["maxOutputTokens"] == 2048
    assert config["thinkingConfig"] == {"thinkingLevel": "low"}
    assert "temperature" not in config
    assert captured["payload"]["systemInstruction"]["parts"][0]["text"] == "stable rules"
    assert captured["headers"]["x-goog-api-key"] == "test-key"


def test_gemini_retries_transient_503_then_returns_success(monkeypatch):
    responses = iter([
        type("Unavailable", (), {"status_code": 503, "headers": {"Retry-After": "0"}})(),
        type("Success", (), {
            "status_code": 200,
            "headers": {},
            "json": staticmethod(lambda: {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}),
        })(),
    ])
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        return next(responses)

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(ai.httpx, "post", fake_post)
    monkeypatch.setattr(ai.time, "sleep", lambda _seconds: None)

    assert ai.GeminiProvider().generate("prompt") == "ok"
    assert len(calls) == 2
