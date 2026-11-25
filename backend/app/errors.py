"""Application errors.

Every error carries a stable machine code, a user-safe message, and an HTTP
status. `details` must never contain stack traces, secrets, or raw commands.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    code: str = "INTERNAL_ERROR"
    http_status: int = 500
    message: str = "Something went wrong on the server."

    def __init__(self, message: str | None = None, details: dict[str, Any] | None = None):
        self.message = message or self.__class__.message
        self.details = details or {}
        super().__init__(self.message)

    def to_payload(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


class InvalidUpload(AppError):
    code = "INVALID_UPLOAD"
    http_status = 400
    message = "That file type is not supported."


class UploadTooLarge(AppError):
    code = "UPLOAD_TOO_LARGE"
    http_status = 413
    message = "That file is larger than the configured upload limit."


class InvalidJobId(AppError):
    code = "INVALID_JOB_ID"
    http_status = 400
    message = "That job id is not valid."


class JobNotFound(AppError):
    code = "JOB_NOT_FOUND"
    http_status = 404
    message = "The requested job was not found."


class StatusUnreadable(AppError):
    code = "STATUS_UNREADABLE"
    http_status = 500
    message = "The job status file could not be read."


class ArtifactNotFound(AppError):
    code = "ARTIFACT_NOT_FOUND"
    http_status = 404
    message = "That file has not been generated for this job."


class JobNotComplete(AppError):
    code = "JOB_NOT_COMPLETE"
    http_status = 409
    message = "This job is still processing. Try again once it finishes."


class ProcessingFailure(AppError):
    code = "PROCESSING_FAILED"
    http_status = 500
    message = "Processing failed. Check the backend logs for details."


class DependencyUnavailable(AppError):
    code = "DEPENDENCY_UNAVAILABLE"
    http_status = 503
    message = "A required tool is unavailable. Is FFmpeg installed and on your PATH?"


class StorageFailure(AppError):
    code = "STORAGE_FAILED"
    http_status = 500
    message = "The file could not be saved. Check available disk space."


class AIUnavailable(AppError):
    code = "AI_UNAVAILABLE"
    http_status = 503
    message = "AI generation is not configured. Add an API key to backend/.env."


class AIFailure(AppError):
    code = "AI_FAILED"
    http_status = 502
    message = "The AI provider could not complete this request."


class AlreadyRunning(AppError):
    code = "ALREADY_RUNNING"
    http_status = 409
    message = "That is already being generated. Hang tight."
