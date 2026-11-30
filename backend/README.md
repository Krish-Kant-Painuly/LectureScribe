# Backend

The LectureScribe backend is a FastAPI service for local media transcription, YouTube caption retrieval, account/session management, transcript search, and on-demand AI notes, summaries, and Ask AI.

For complete setup instructions, configuration, privacy notes, API behavior, and test commands, see the [project README](../README.md).

## Quick start (PowerShell)

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` as needed, ensure FFmpeg and FFprobe are available, then run:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Run the backend test suite with:

```powershell
pip install -r requirements-dev.txt
pytest
```

Runtime uploads, SQLite data, transcripts, generated notes, and summaries are written under `data/` and are intentionally ignored by Git.
