# LectureScribe

LectureScribe is a local web app for turning lecture recordings into searchable, timestamped transcripts. It also supports YouTube caption retrieval, generated summaries and notes, and transcript-grounded Ask AI.

## Features

- Upload supported audio and video files and transcribe them with Faster-Whisper.
- Paste a YouTube URL to retrieve captions with `yt-dlp` when a caption track is available. This path does not download the YouTube video or audio; some videos have no retrievable captions.
- Play uploaded media alongside its timestamped transcript and seek by selecting a transcript segment.
- Generate summaries and study notes on demand, and ask questions about a recording with transcript retrieval and timestamp references.
- Create an account and access recordings saved by the local backend instance.
- Export transcript text and subtitle files, and download generated notes or summaries.

## How data and AI are handled

This project runs as a local development app by default; it is not a hosted service. Uploaded files, transcripts, generated artifacts, accounts, and session data are stored under `backend/data/` on the machine running the backend.

Transcription uses Faster-Whisper locally. If `AI_PROVIDER=gemini`, transcript text and prompts are sent to Google's Gemini API for Ask AI, notes, summaries, and embeddings. If `AI_PROVIDER=ollama`, those AI requests go to the configured Ollama service instead. `AI_PROVIDER=none` disables AI-generated features. YouTube caption retrieval makes requests to YouTube through `yt-dlp`.

Use recordings and API credentials you are authorized to process. Do not commit `.env` files, uploaded media, database files, or generated user data.

## Requirements

- Python 3.12 recommended (the backend dependencies are listed in `backend/requirements.txt`).
- Node.js and npm (frontend versions are pinned by `frontend/package-lock.json`).
- FFmpeg and FFprobe available on `PATH` for uploaded media processing.
- A Gemini API key for Gemini-powered AI features, or a running Ollama service and downloaded models for local AI. Transcription itself does not require an AI API key.

The default backend upload limit is 2 GiB. Allowed upload extensions are configurable in `backend/.env`; see `ALLOWED_EXTENSIONS` in the template. Actual processing time depends on recording duration, hardware, model, and whether the Whisper model has already been downloaded.

## Setup

Open two PowerShell terminals from the project root.

### 1. Configure and start the backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` for your setup. To use Gemini, set `GEMINI_API_KEY` to your own key. The template defaults to Gemini; set `AI_PROVIDER=ollama` and configure the Ollama models if you prefer Ollama, or use `AI_PROVIDER=none` to disable AI generation.

Install FFmpeg if it is not already available, then start the backend:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The first transcription may download the configured Whisper model. Backend API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs), and the health endpoint is [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health).

### 2. Configure and start the frontend

In the second terminal, from the project root:

```powershell
cd frontend
npm ci
Copy-Item .env.local.example .env.local
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). The frontend template points to the local backend at `http://127.0.0.1:8000`. If you change the backend address, update `NEXT_PUBLIC_API_URL` in `frontend/.env.local` and the matching `CORS_ORIGINS` in `backend/.env`.

## Configuration

Backend settings are documented with safe development defaults in [`backend/.env.example`](backend/.env.example). Keep your actual `backend/.env` private. Frontend API configuration is in [`frontend/.env.local.example`](frontend/.env.local.example); copy it to `.env.local` for local use.

Important settings include:

| Setting | Purpose |
| --- | --- |
| `AI_PROVIDER` | `gemini`, `ollama`, or `none` |
| `GEMINI_API_KEY` | Gemini API credential; keep secret and never commit it |
| `WHISPER_MODEL` | Faster-Whisper model size and accuracy/speed tradeoff |
| `MAX_UPLOAD_SIZE_BYTES` | Maximum upload size; defaults to 2 GiB |
| `DATA_DIR` | Local location for database and recording data |
| `CORS_ORIGINS` | Frontend origins allowed to call the backend |

For HTTPS hosting, configure secure cookies and exact trusted origins. The default configuration is for local development, not production deployment.

## Tests and build commands

Backend tests:

```powershell
cd backend
pip install -r requirements-dev.txt
pytest
```

Frontend production build:

```powershell
cd frontend
npm run build
```

## Project layout

```text
backend/
  app/             FastAPI routes, transcription, storage, auth, AI, and retrieval
  tests/           Backend tests
  data/            Local runtime data (ignored by Git; only .gitkeep is committed)
  requirements.txt Runtime dependencies
  .env.example     Safe configuration template
frontend/
  app/             Next.js application and styles
  components/      Reusable interface components
  lib/             API client and shared types
```

The backend and frontend READMEs contain component-specific notes. The backend account and recording database is local to that backend installation; this repository does not provide a hosted multi-user deployment.
