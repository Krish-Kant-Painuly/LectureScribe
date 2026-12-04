"""Text generation provider.

One small interface with two implementations. Swapping Gemini for a local
Ollama model is a single .env change, not a refactor.
"""

from __future__ import annotations

import json
import random
import time
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.cancellation import CancellationToken, RequestCancelled
from app.config import settings
from app.errors import AIFailure, AIUnavailable
from app.logging import get_logger

log = get_logger("ai")


class AIProvider(ABC):
    name: str = "base"

    @abstractmethod
    def generate(
        self,
        prompt: str,
        system: str | None = None,
        *,
        max_output_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> str:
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

    def generate(
        self,
        prompt: str,
        system: str | None = None,
        *,
        max_output_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> str:
        started = time.perf_counter()
        url = f"{self.base_url}/models/{self.model}:generateContent"
        is_gemini_4 = self.model.startswith("gemini-4-")
        # Hydrogen's output cap includes reasoning tokens. Ask AI's legacy
        # 320-token cap can be exhausted before any user-visible JSON answer.
        # Give Gemini 4 enough room and use low thinking for interactive Q&A.
        output_limit = (
            max(max_output_tokens or 8192, 2048)
            if is_gemini_4 and max_output_tokens
            else (max_output_tokens or 8192)
        )
        generation_config: dict = {"maxOutputTokens": output_limit}
        if not is_gemini_4:
            generation_config["temperature"] = 0.3
        if is_gemini_4 and max_output_tokens:
            generation_config["thinkingConfig"] = {"thinkingLevel": "low"}
        if max_output_tokens or response_schema:
            generation_config["responseMimeType"] = "application/json"
        if response_schema:
            generation_config["responseJsonSchema"] = response_schema
        payload: dict = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": generation_config,
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        if cancellation is not None:
            return self._generate_cancellable(url, payload, started, output_limit, cancellation)

        response: httpx.Response | None = None
        max_attempts = 3
        for attempt in range(max_attempts):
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

            # Google may temporarily return 5xx while a model is at capacity.
            # Retry a small, bounded number of times with jitter; never retry
            # authentication, quota, or malformed-request errors.
            if response.status_code < 500 or attempt == max_attempts - 1:
                break
            retry_after = response.headers.get("Retry-After", "")
            try:
                delay = min(8.0, max(0.0, float(retry_after))) if retry_after else 2**attempt + random.uniform(0, 0.5)
            except ValueError:
                delay = 2**attempt + random.uniform(0, 0.5)
            log.warning(
                "gemini_retrying_transient_error",
                status=response.status_code,
                attempt=attempt + 1,
                max_attempts=max_attempts,
                retry_seconds=round(delay, 2),
                model=self.model,
            )
            time.sleep(delay)

        assert response is not None

        if response.status_code == 429:
            raise AIFailure("Rate limit reached on the AI provider. Wait a moment and try again.")
        if response.status_code in (401, 403):
            raise AIUnavailable("The Gemini API key was rejected. Check GEMINI_API_KEY in backend/.env.")
        if response.status_code >= 400:
            try:
                error_data = response.json().get("error", {})
                provider_message = str(error_data.get("message", "")).strip()
            except (json.JSONDecodeError, AttributeError, TypeError):
                provider_message = ""
            log.error(
                "gemini_http_error",
                status=response.status_code,
                model=self.model,
                provider_message=provider_message[:500] or "(no error message returned)",
            )
            if response.status_code >= 500:
                raise AIFailure(
                    "Gemini is temporarily unavailable after several attempts. Please try again shortly."
                )
            raise AIFailure(f"The AI provider returned an error (HTTP {response.status_code}).")

        try:
            data = response.json()
            candidates = data.get("candidates") or []
            if not candidates:
                prompt_feedback = data.get("promptFeedback") or {}
                log.warning(
                    "gemini_empty_response",
                    model=self.model,
                    block_reason=prompt_feedback.get("blockReason"),
                    usage=data.get("usageMetadata"),
                )
                raise AIFailure("The AI provider returned no content. Your transcript may have been blocked.")
            candidate = candidates[0]
            parts = candidate.get("content", {}).get("parts") or []
            text = "".join(part.get("text", "") for part in parts).strip()
        except (json.JSONDecodeError, AttributeError, IndexError, TypeError) as exc:
            raise AIFailure("The AI provider returned an unreadable response.") from exc

        if not text:
            usage = data.get("usageMetadata") or {}
            log.warning(
                "gemini_empty_response",
                model=self.model,
                finish_reason=candidate.get("finishReason"),
                prompt_feedback=data.get("promptFeedback"),
                thoughts_tokens=usage.get("thoughtsTokenCount"),
                candidate_tokens=usage.get("candidatesTokenCount"),
                output_limit=output_limit,
            )
            raise AIFailure(
                "Gemini finished without returning answer text. Please retry; if it continues, check the backend log for its finish reason."
            )
        log.info(
            "gemini_generation_timing",
            seconds=round(time.perf_counter() - started, 3),
            max_output_tokens=output_limit,
        )
        return text

    def _generate_cancellable(
        self,
        url: str,
        payload: dict,
        started: float,
        output_limit: int,
        cancellation: CancellationToken,
    ) -> str:
        """Stream Ask AI output so a Stop action can close the provider request."""
        stream_url = url.replace(":generateContent", ":streamGenerateContent") + "?alt=sse"
        text_parts: list[str] = []
        retry_delay: float | None = None
        for attempt in range(3):
            cancellation.raise_if_cancelled()
            retry_delay = None
            try:
                with httpx.stream(
                    "POST",
                    stream_url,
                    json=payload,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    timeout=settings.AI_TIMEOUT_SECONDS,
                ) as response:
                    close_response = response.close
                    cancellation.attach_response(close_response)
                    try:
                        if response.status_code >= 500 and attempt < 2:
                            retry_after = response.headers.get("Retry-After", "")
                            try:
                                retry_delay = min(8.0, max(0.0, float(retry_after))) if retry_after else 2**attempt + random.uniform(0, 0.5)
                            except ValueError:
                                retry_delay = 2**attempt + random.uniform(0, 0.5)
                            log.warning(
                                "gemini_retrying_transient_error",
                                status=response.status_code,
                                attempt=attempt + 1,
                                max_attempts=3,
                                retry_seconds=round(retry_delay, 2),
                                model=self.model,
                            )
                        elif response.status_code >= 400:
                            body = response.read()
                            if response.status_code in (401, 403):
                                raise AIUnavailable("The Gemini API key was rejected. Check GEMINI_API_KEY in backend/.env.")
                            if response.status_code >= 500:
                                raise AIFailure("Gemini is temporarily unavailable after several attempts. Please try again shortly.")
                            try:
                                error_data = json.loads(body).get("error", {})
                                provider_message = str(error_data.get("message", "")).strip()
                            except (json.JSONDecodeError, AttributeError, TypeError):
                                provider_message = ""
                            log.error("gemini_http_error", status=response.status_code, model=self.model, provider_message=provider_message[:500] or "(no error message returned)")
                            raise AIFailure(f"The AI provider returned an error (HTTP {response.status_code}).")
                        else:
                            for line in response.iter_lines():
                                cancellation.raise_if_cancelled()
                                if not line.startswith("data:"):
                                    continue
                                chunk_text = line[5:].strip()
                                if not chunk_text or chunk_text == "[DONE]":
                                    continue
                                try:
                                    chunk = json.loads(chunk_text)
                                except json.JSONDecodeError:
                                    continue
                                for candidate in chunk.get("candidates", []):
                                    for part in candidate.get("content", {}).get("parts", []):
                                        if not part.get("thought") and isinstance(part.get("text"), str):
                                            text_parts.append(part["text"])
                            break
                    finally:
                        cancellation.detach_response(close_response)
            except RequestCancelled:
                raise
            except httpx.HTTPError as exc:
                if cancellation.cancelled:
                    raise RequestCancelled() from exc
                raise AIFailure("Could not reach the AI provider. Check your internet connection.") from exc
            except Exception as exc:
                if cancellation.cancelled:
                    raise RequestCancelled() from exc
                raise

            if retry_delay is not None:
                if cancellation.wait(retry_delay):
                    raise RequestCancelled()
                continue
            break

        cancellation.raise_if_cancelled()
        text = "".join(text_parts).strip()
        if not text:
            raise AIFailure("The AI provider returned no content. Please try again.")
        log.info("gemini_generation_timing", seconds=round(time.perf_counter() - started, 3), max_output_tokens=output_limit, streaming=True)
        return text


class OllamaProvider(AIProvider):
    name = "ollama"

    def __init__(self) -> None:
        self.base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        self.model = settings.OLLAMA_MODEL.strip()

    def warm(self) -> None:
        """Ask Ollama to load the answer model before the user submits a question."""
        try:
            response = httpx.post(
                f"{self.base_url}/api/generate",
                json={"model": self.model, "stream": False, "keep_alive": settings.OLLAMA_KEEP_ALIVE},
                timeout=settings.AI_TIMEOUT_SECONDS,
            )
            if response.status_code >= 400:
                log.warning("ollama_warmup_failed", status=response.status_code)
        except httpx.HTTPError as exc:
            log.warning("ollama_warmup_failed", reason=type(exc).__name__)

    def generate(
        self,
        prompt: str,
        system: str | None = None,
        *,
        max_output_tokens: int | None = None,
        response_schema: dict[str, Any] | None = None,
        cancellation: CancellationToken | None = None,
    ) -> str:
        started = time.perf_counter()
        try:
            payload = {
                "model": self.model,
                "prompt": prompt,
                "system": system or "",
                "stream": cancellation is not None,
                "options": {
                    "temperature": 0.2 if max_output_tokens else 0.3,
                    **({"num_predict": max_output_tokens} if max_output_tokens else {}),
                },
                "keep_alive": settings.OLLAMA_KEEP_ALIVE,
            }
            # Ask AI uses max_output_tokens for its structured JSON response.
            # Ollama's JSON mode prevents malformed object syntax from small
            # local models; ordinary prose generation remains unconstrained.
            if max_output_tokens:
                payload["format"] = "json"
            if cancellation is None:
                response = httpx.post(
                    f"{self.base_url}/api/generate",
                    json=payload,
                    timeout=settings.AI_TIMEOUT_SECONDS,
                )
            else:
                response_text: list[str] = []
                final_data: dict = {}
                with httpx.stream(
                    "POST",
                    f"{self.base_url}/api/generate",
                    json=payload,
                    timeout=settings.AI_TIMEOUT_SECONDS,
                ) as response:
                    close_response = response.close
                    cancellation.attach_response(close_response)
                    try:
                        cancellation.raise_if_cancelled()
                        if response.status_code >= 400:
                            raise AIFailure(f"Ollama returned an error (HTTP {response.status_code}).")
                        for line in response.iter_lines():
                            cancellation.raise_if_cancelled()
                            if not line:
                                continue
                            try:
                                data = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            response_text.append(data.get("response", ""))
                            if data.get("done"):
                                final_data = data
                    finally:
                        cancellation.detach_response(close_response)
                response_text_joined = "".join(response_text).strip()
                if not response_text_joined:
                    cancellation.raise_if_cancelled()
                    raise AIFailure("Ollama returned an empty response.")
                log.info(
                    "ollama_generation_timing",
                    seconds=round(time.perf_counter() - started, 3),
                    load_seconds=round(final_data.get("load_duration", 0) / 1_000_000_000, 3),
                    prompt_seconds=round(final_data.get("prompt_eval_duration", 0) / 1_000_000_000, 3),
                    generation_seconds=round(final_data.get("eval_duration", 0) / 1_000_000_000, 3),
                    prompt_tokens=final_data.get("prompt_eval_count"),
                    generated_tokens=final_data.get("eval_count"),
                    max_output_tokens=max_output_tokens,
                    streaming=True,
                )
                return response_text_joined
        except httpx.HTTPError as exc:
            if cancellation is not None and cancellation.cancelled:
                raise RequestCancelled() from exc
            raise AIUnavailable(
                "Could not reach Ollama. Is it running? Try: ollama serve"
            ) from exc
        except Exception as exc:
            if cancellation is not None and cancellation.cancelled:
                raise RequestCancelled() from exc
            raise

        if response.status_code >= 400:
            raise AIFailure(f"Ollama returned an error (HTTP {response.status_code}).")
        data = response.json()
        text = (data.get("response") or "").strip()
        if not text:
            raise AIFailure("Ollama returned an empty response.")
        log.info(
            "ollama_generation_timing",
            seconds=round(time.perf_counter() - started, 3),
            load_seconds=round(data.get("load_duration", 0) / 1_000_000_000, 3),
            prompt_seconds=round(data.get("prompt_eval_duration", 0) / 1_000_000_000, 3),
            generation_seconds=round(data.get("eval_duration", 0) / 1_000_000_000, 3),
            prompt_tokens=data.get("prompt_eval_count"),
            generated_tokens=data.get("eval_count"),
            max_output_tokens=max_output_tokens,
        )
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


def warm_local_provider() -> None:
    """Warm local inference only when Ask AI is opened; never blocks an API request."""
    if settings.ai_provider == "ollama":
        OllamaProvider().warm()
