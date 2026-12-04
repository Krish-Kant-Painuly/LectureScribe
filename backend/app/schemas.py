"""HTTP and job-state contracts.

These models describe data shapes only. No filesystem, FFmpeg, or model logic
belongs here.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

STATUS_VERSION = 2

JobState = Literal[
    "queued",
    "extracting_audio",
    "transcribing",
    "generating_artifacts",
    "completed",
    "failed",
    "cancelled",
]

StageStatus = Literal["idle", "pending", "running", "ready", "failed"]

DerivedKind = Literal["notes", "summary"]
ArtifactKind = Literal["txt", "srt", "json", "notes", "summary"]


class Word(BaseModel):
    start: float
    end: float
    word: str


class Segment(BaseModel):
    id: int
    start: float
    end: float
    text: str
    words: list[Word] = Field(default_factory=list)


class TranscriptionResult(BaseModel):
    language: str | None = None
    language_probability: float | None = None
    duration: float = 0.0
    model: str = ""
    text: str = ""
    segments: list[Segment] = Field(default_factory=list)


class Artifacts(BaseModel):
    txt: bool = False
    srt: bool = False
    transcript_json: bool = Field(default=False, alias="json")
    notes: bool = False
    summary: bool = False


class Stage(BaseModel):
    status: StageStatus = "idle"
    message: str | None = None
    updated_at: str | None = None


class Stages(BaseModel):
    audio: Stage = Field(default_factory=Stage)
    transcription: Stage = Field(default_factory=Stage)
    artifacts: Stage = Field(default_factory=Stage)
    notes: Stage = Field(default_factory=Stage)
    summary: Stage = Field(default_factory=Stage)


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class JobStatus(BaseModel):
    """The full contract of status.json and of GET /api/jobs/{job_id}."""

    version: int = STATUS_VERSION
    job_id: str
    state: JobState = "queued"
    progress: int = 0
    message: str = "Waiting to start"
    filename: str = ""
    source_type: Literal["upload", "audio", "youtube"] = "upload"
    youtube_video_id: str | None = None
    media_ext: str = ""
    size_bytes: int = 0
    created_at: str
    updated_at: str
    duration_seconds: float | None = None
    language: str | None = None
    model: str | None = None
    artifacts: Artifacts = Field(default_factory=Artifacts)
    stages: Stages = Field(default_factory=Stages)
    warnings: list[str] = Field(default_factory=list)
    error: ErrorInfo | None = None


class UploadResponse(BaseModel):
    job_id: str
    state: JobState
    filename: str
    source_type: Literal["upload", "audio"] = "upload"


class YouTubeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class YouTubeResponse(UploadResponse):
    youtube_video_id: str


class HealthResponse(BaseModel):
    status: str = "ok"
    app: str
    version: int = STATUS_VERSION
    ffmpeg: bool
    ai_enabled: bool
    ai_provider: str
    whisper_model: str
    whisper_device: str


class JobSummary(BaseModel):
    job_id: str
    filename: str
    source_type: Literal["upload", "audio", "youtube"] = "upload"
    youtube_video_id: str | None = None
    media_ext: str = ""
    state: JobState
    progress: int
    created_at: str
    duration_seconds: float | None = None


class JobListResponse(BaseModel):
    jobs: list[JobSummary]


class RenameJobRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value or any(char in value for char in ("/", "\\", "\0")):
            raise ValueError("Enter a valid recording name.")
        if any(ord(char) < 32 for char in value):
            raise ValueError("Recording names cannot contain control characters.")
        return value


class TranscriptResponse(BaseModel):
    job_id: str
    language: str | None = None
    duration: float | None = None
    text: str
    segments: list[Segment]


class DerivedResponse(BaseModel):
    job_id: str
    kind: DerivedKind
    status: StageStatus
    message: str | None = None


class DerivedContentResponse(BaseModel):
    job_id: str
    kind: DerivedKind
    content: str


class RegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2 or any(ord(char) < 32 for char in value):
            raise ValueError("Enter a username with at least 2 characters.")
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or value.startswith("@") or value.endswith("@") or "." not in value.rsplit("@", 1)[-1]:
            raise ValueError("Enter a valid email address.")
        return value


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class AccountResponse(BaseModel):
    id: int
    username: str
    email: str


class AskQuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    request_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter a question about this recording.")
        return value


class AskSource(BaseModel):
    source_id: str
    start: float
    end: float
    excerpt: str


class AskMessage(BaseModel):
    message_id: int
    role: Literal["user", "assistant"]
    content: str
    sources: list[AskSource] = Field(default_factory=list)
    created_at: str


class AskHistoryResponse(BaseModel):
    messages: list[AskMessage]


class AskTurnResponse(BaseModel):
    user_message: AskMessage
    assistant_message: AskMessage
