"""Text generation provider.

One small interface with two implementations. Swapping Gemini for a local
Ollama model is a single .env change, not a refactor.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod

import httpx

from app.config import settings
from app.errors import AIFailure, AIUnavailable
from app.logging import get_logger

log = get_logger("ai")


class AIProvider(ABC):
    name: str = "base"

    @abstractmethod
    def generate(self, prompt: str, system: str | None = None) -> str:
        """Return generated text or raise AIFailure."""


class GeminiProvider(AIProvider):
    name = "gemini"

    def __init__(self) -> None:
        self.api_key = settings.GEMINI_API_KEY.strip()
        self.model = settings.GEMINI_MODEL.strip()
        self.base_url = settings.GEMINI_BASE_URL.rstrip("/")
        if not self.api_key:
            raise AIUnavailable(
                "No Gemini API key found. Add GEMINI_API_KEY to backend/.env and restart the backend."
            )

    def generate(self, prompt: str, system: str | None = None) -> str:
        url = f"{self.base_url}/models/{self.model}:generateContent"
        payload: dict = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 8192},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        try:
            response = httpx.post(
                url,
                json=payload,
                headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                timeout=settings.AI_TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException as exc:
            raise AIFailure("The AI request timed out. Try again.") from exc
        except httpx.HTTPError as exc:
            raise AIFailure("Could not reach the AI provider. Check your internet connection.") from exc

        if response.status_code == 429:
            raise AIFailure("Rate limit reached on the AI provider. Wait a moment and try again.")
        if response.status_code in (401, 403):
            raise AIUnavailable("The Gemini API key was rejected. Check GEMINI_API_KEY in backend/.env.")
        if response.status_code >= 400:
            log.error("gemini_http_error", status=response.status_code)
            raise AIFailure(f"The AI provider returned an error (HTTP {response.status_code}).")

        try:
            data = response.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise AIFailure("The AI provider returned no content. Your transcript may have been blocked.")
            parts = candidates[0].get("content", {}).get("parts") or []
            text = "".join(part.get("text", "") for part in parts).strip()
        except (json.JSONDecodeError, AttributeError, IndexError, TypeError) as exc:
            raise AIFailure("The AI provider returned an unreadable response.") from exc

        if not text:
            raise AIFailure("The AI provider returned an empty response.")
        return text


class OllamaProvider(AIProvider):
    name = "ollama"

    def __init__(self) -> None:
        self.base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        self.model = settings.OLLAMA_MODEL.strip()

    def generate(self, prompt: str, system: str | None = None) -> str:
        try:
            response = httpx.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "system": system or "",
                    "stream": False,
                    "options": {"temperature": 0.3},
                },
                timeout=settings.AI_TIMEOUT_SECONDS,
            )
        except httpx.HTTPError as exc:
            raise AIUnavailable(
                "Could not reach Ollama. Is it running? Try: ollama serve"
            ) from exc

        if response.status_code >= 400:
            raise AIFailure(f"Ollama returned an error (HTTP {response.status_code}).")
        text = (response.json().get("response") or "").strip()
        if not text:
            raise AIFailure("Ollama returned an empty response.")
        return text


def get_provider() -> AIProvider:
    provider = settings.ai_provider
    if provider == "gemini":
        return GeminiProvider()
    if provider == "ollama":
        return OllamaProvider()
    raise AIUnavailable(
        "AI generation is switched off. Set AI_PROVIDER=gemini and add GEMINI_API_KEY in backend/.env."
    )
