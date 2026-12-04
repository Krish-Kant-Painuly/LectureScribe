"""Application configuration.

Loads settings from environment variables and backend/.env.
This module never opens files, creates directories, or loads models at import
time. It only describes configuration.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---------------------------------------------------------------- app
    APP_NAME: str = "LectureScribe AI"
    ENVIRONMENT: str = "development"
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # Comma separated. Kept as a plain string so a malformed .env value can
    # never crash startup with a JSON parsing error.
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # ------------------------------------------------------------ storage
    DATA_DIR: Path = Path("./data")
    AUTH_SESSION_DAYS: int = 10
    AUTH_COOKIE_SECURE: bool = False  # Set true when served over HTTPS.
    MAX_UPLOAD_SIZE_BYTES: int = 2_147_483_648  # 2 GiB
    ALLOWED_EXTENSIONS: str = ".mp4,.mkv,.mov,.webm,.avi,.mp3,.wav,.m4a,.flac,.ogg"

    # ------------------------------------------------------------- ffmpeg
    FFMPEG_BINARY: str = "ffmpeg"
    FFPROBE_BINARY: str = "ffprobe"
    FFMPEG_TIMEOUT_SECONDS: int = 3600
    AUDIO_SAMPLE_RATE: int = 16000
    AUDIO_CHANNELS: int = 1

    # ------------------------------------------------------------ whisper
    # tiny | base | small | medium | large-v3 | large-v3-turbo
    WHISPER_MODEL: str = "small"
    WHISPER_DEVICE: str = "cpu"
    WHISPER_COMPUTE_TYPE: str = "int8"
    WHISPER_BEAM_SIZE: int = 1
    WHISPER_LANGUAGE: str = ""  # empty => auto detect
    WHISPER_VAD_FILTER: bool = True
    WHISPER_WORD_TIMESTAMPS: bool = True
    WHISPER_CPU_THREADS: int = 0  # 0 => let CTranslate2 decide

    # --------------------------------------------------------------- jobs
    MAX_WORKERS: int = 1  # transcription workers. Keep at 1 on a laptop.
    DERIVED_MAX_WORKERS: int = 2  # notes / summary workers (text only)
    POLL_INTERVAL_SECONDS: int = 2

    # ----------------------------------------------------------------- ai
    AI_PROVIDER: str = "gemini"  # gemini | ollama | none
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "llama3.1:8b"
    OLLAMA_EMBEDDING_MODEL: str = "qwen3-embedding:0.6b"
    OLLAMA_KEEP_ALIVE: str = "15m"
    ASK_AI_MAX_OUTPUT_TOKENS: int = 1200
    ASK_AI_TOP_K: int = 4
    RAG_CHUNK_CHARS: int = 1100
    RAG_TOP_K: int = 6
    RAG_MIN_SIMILARITY: float = 0.27
    AI_TIMEOUT_SECONDS: int = 240
    AI_CHUNK_CHARS: int = 12000  # transcript window size for map-reduce

    # ------------------------------------------------------------ logging
    LOG_LEVEL: str = "INFO"

    # ----------------------------------------------------------- computed
    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_extensions(self) -> set[str]:
        out: set[str] = set()
        for raw in self.ALLOWED_EXTENSIONS.split(","):
            ext = raw.strip().lower()
            if not ext:
                continue
            if not ext.startswith("."):
                ext = f".{ext}"
            out.add(ext)
        return out

    @property
    def allowed_video_extensions(self) -> set[str]:
        video = {".mp4", ".mkv", ".mov", ".webm", ".avi"}
        return self.allowed_extensions & video

    @property
    def allowed_audio_extensions(self) -> set[str]:
        audio = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}
        return self.allowed_extensions & audio

    @property
    def data_root(self) -> Path:
        return self.DATA_DIR.expanduser().resolve()

    @property
    def jobs_root(self) -> Path:
        return self.data_root / "jobs"

    @property
    def whisper_language(self) -> str | None:
        return self.WHISPER_LANGUAGE.strip() or None

    @property
    def ai_provider(self) -> str:
        return self.AI_PROVIDER.strip().lower()

    @property
    def ai_enabled(self) -> bool:
        if self.ai_provider == "gemini":
            return bool(self.GEMINI_API_KEY.strip())
        if self.ai_provider == "ollama":
            return True
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
