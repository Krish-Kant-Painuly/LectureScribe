"""Application entrypoint.

Builds the FastAPI app, registers routers and error handlers. Contains no
processing logic of its own.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import audio, database, storage
from app.api import auth as auth_api, downloads, health, jobs as jobs_api, upload, youtube
from app.config import settings
from app.errors import AppError
from app.jobs import job_manager
from app.logging import configure_logging, get_logger

configure_logging()
log = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    job_manager.startup()
    storage.ensure_roots()
    database.initialize()
    ffmpeg_ok = audio.ffmpeg_available()
    reaped = job_manager.reap_interrupted_jobs()

    log.info(
        "application_started",
        app=settings.APP_NAME,
        data_root=str(settings.data_root),
        whisper_model=settings.WHISPER_MODEL,
        whisper_device=settings.WHISPER_DEVICE,
        compute_type=settings.WHISPER_COMPUTE_TYPE,
        ffmpeg=ffmpeg_ok,
        ai_provider=settings.ai_provider,
        ai_enabled=settings.ai_enabled,
        interrupted_jobs_reaped=reaped,
    )
    if not ffmpeg_ok:
        log.warning(
            "ffmpeg_missing",
            hint="Install FFmpeg and make sure ffmpeg and ffprobe are on your PATH. Uploads will fail until then.",
        )
    if not settings.ai_enabled:
        log.warning(
            "ai_disabled",
            hint="Notes and summaries need GEMINI_API_KEY in backend/.env. Transcription works without it.",
        )

    try:
        yield
    finally:
        job_manager.shutdown()
        log.info("application_stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description="Local lecture transcription with on-demand AI notes and summaries.",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "Content-Range", "Accept-Ranges"],
    )

    app.include_router(health.router)
    app.include_router(auth_api.router)
    app.include_router(upload.router)
    app.include_router(youtube.router)
    app.include_router(jobs_api.router)
    app.include_router(downloads.router)

    @app.middleware("http")
    async def check_mutation_origin(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin and origin.rstrip("/") not in {item.rstrip("/") for item in settings.cors_origins}:
                return JSONResponse(status_code=403, content={"error": {"code": "INVALID_ORIGIN", "message": "This request origin is not allowed.", "details": {}}})
        return await call_next(request)

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.http_status, content=exc.to_payload())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "The request was not valid.",
                    "details": {"fields": [".".join(str(p) for p in e["loc"]) for e in exc.errors()][:8]},
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Log the shape of the failure, never leak it to the client.
        log.error("unhandled_exception", path=request.url.path, reason=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Something went wrong on the server.",
                    "details": {},
                }
            },
        )

    @app.get("/", include_in_schema=False)
    async def root() -> dict:
        return {
            "app": settings.APP_NAME,
            "docs": "/docs",
            "health": "/health",
        }

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=False)
