# LectureScribe AI - Backend

Local FastAPI service that turns a lecture recording into a transcript, then
generates study notes and a summary on demand.

Transcription runs **entirely on your machine**. Nothing is uploaded anywhere.
Only the notes/summary buttons call out to an AI provider, and only the
transcript text is sent.

---

## 1. Prerequisites

| Requirement | Notes |
|---|---|
| Python 3.10 - 3.12 | 3.12 recommended. Tick **Add python.exe to PATH** in the installer. |
| FFmpeg | Needed for audio extraction. See below. |
| ~2 GB free disk | Whisper `small` weights (~500 MB) plus your uploads. |
| Gemini API key | Optional. Only for notes and summaries. |

### Installing FFmpeg on Windows 11

Easiest route, in PowerShell:

```powershell
winget install Gyan.FFmpeg
```

Then **close and reopen your terminal** and confirm:

```powershell
ffmpeg -version
ffprobe -version
```

Both must print a version. If they do not, add FFmpeg's `bin` folder to your
PATH, or set full paths in `.env`:

```env
FFMPEG_BINARY=C:/ffmpeg/bin/ffmpeg.exe
FFPROBE_BINARY=C:/ffmpeg/bin/ffprobe.exe
```

---

## 2. Setup

From the `backend/` folder in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
```

> If PowerShell blocks activation, run
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and retry.

Open `.env` and paste your Gemini key (free from
https://aistudio.google.com/apikey):

```env
GEMINI_API_KEY=your_key_here
```

Leave it blank if you only want transcripts. The app still runs; the notes and
summary buttons will just report that AI is not configured.

---

## 3. Run

From `backend/`, start Uvicorn with the project virtual environment's Python.
This matters because the system Python may have a different PyAV version, which
can break Faster-Whisper audio decoding even when FFmpeg extraction succeeds.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

If you activated `.venv` in the current terminal, `python -m uvicorn ...` is
also fine. Avoid launching with a global Python that has PyAV 19 or newer.

- API root: http://127.0.0.1:8000
- Interactive docs: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

Check `/health` first. It reports whether FFmpeg was found and whether AI is
configured, without loading any model.

**First upload is slow.** Whisper downloads its weights once (~500 MB for
`small`) and caches them in `%USERPROFILE%\.cache\huggingface`. Every run after
that is offline.

---

## 4. Performance on your machine

CPU-only with Intel UHD graphics, 16 GB RAM. The GPU is not used: Whisper needs
CUDA, and Intel integrated graphics cannot provide it. So this is a CPU job,
and the model size is your only real lever.

| Model | Disk | RAM (int8) | Rough speed, CPU | Quality |
|---|---|---|---|---|
| `tiny` | 75 MB | ~0.5 GB | ~20x realtime | Sloppy. Smoke tests only. |
| `base` | 145 MB | ~1 GB | ~10x realtime | Fine while developing. |
| **`small`** | 480 MB | ~1.5 GB | **~4-6x realtime** | **Default. Good with jargon.** |
| `medium` | 1.5 GB | ~4 GB | ~1.5x realtime | Slow. Rarely worth it here. |
| `large-v3-turbo` | 810 MB | ~2.5 GB | ~2x realtime | Best accuracy per second on CPU. |

"4x realtime" means a 60 minute lecture takes roughly 10-15 minutes. Set it in
`.env`:

```env
WHISPER_MODEL=small
```

Two settings that matter and are already on:

- `WHISPER_VAD_FILTER=true` - skips silence. Stops Whisper looping the same
  phrase during long pauses, which is the single most common Whisper artefact
  in lecture recordings.
- `WHISPER_COMPUTE_TYPE=int8` - 8-bit quantisation. Roughly 2x faster on CPU
  for a barely measurable accuracy cost.

If transcription feels sluggish, try `WHISPER_CPU_THREADS=4` (match your
physical core count) and set `WHISPER_LANGUAGE=en` to skip language detection.

---

## 5. API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Backend, FFmpeg and AI readiness. No model load. |
| POST | `/api/upload` | Multipart field `file`. Returns `202` with a `job_id`. |
| POST | `/api/youtube` | JSON body `{"url":"https://youtu.be/..."}`. Returns `202` with a `job_id`; retrieves existing YouTube captions via yt-dlp (no audio/video download). |
| GET | `/api/jobs` | Recent jobs, newest first. |
| GET | `/api/jobs/{id}` | Full job status. Poll this. |
| GET | `/api/jobs/{id}/transcript` | Structured transcript with word timings. |
| GET | `/api/jobs/{id}/media` | Original file, range-enabled so it can seek. |
| POST | `/api/jobs/{id}/generate/notes` | Queue notes generation. |
| POST | `/api/jobs/{id}/generate/summary` | Queue summary generation. |
| GET | `/api/jobs/{id}/content/{notes\|summary}` | Markdown for in-browser display. |
| GET | `/api/jobs/{id}/download/{txt\|srt\|json\|notes\|summary}` | File download. |

Every error uses one shape, with a stable `code` your frontend can branch on:

```json
{ "error": { "code": "JOB_NOT_FOUND", "message": "The requested job was not found.", "details": {} } }
```

### Job states

`queued` -> `extracting_audio` -> `transcribing` -> `generating_artifacts` -> `completed`
(or `failed`)

`progress` during `transcribing` is measured from real segment timings against
total duration, not invented.

YouTube jobs use existing creator-provided captions when available, then fall
back to auto-generated captions. Caption timestamps become the transcript
segments directly; Whisper is not run for these jobs. If yt-dlp cannot retrieve
a caption track, the job fails with `YOUTUBE_CAPTIONS_UNAVAILABLE`. The backend
does not download YouTube video or audio.

### Why notes and summary are separate

They are **stages**, not part of the pipeline. `status.json` tracks each one
independently under `stages`:

```json
"stages": {
  "audio":         { "status": "ready" },
  "transcription": { "status": "ready" },
  "artifacts":     { "status": "ready" },
  "notes":         { "status": "ready" },
  "summary":       { "status": "failed", "message": "Rate limit reached..." }
}
```

If Gemini rate-limits your summary, the job stays `completed`, the transcript
stays downloadable, and the problem shows up in `warnings`. A binary
completed/failed job would have thrown away a perfectly good transcript.

---

## 6. Storage

```
backend/data/jobs/<job_id>/
  original.mp4      preserved upload, never deleted automatically
  audio.wav         normalised mono 16 kHz intermediate
  transcript.txt    readable, timestamped
  transcript.srt    subtitle cues
  transcript.json   segments + word timings + metadata
  notes.md          only if you asked for notes
  summary.md        only if you asked for a summary
  status.json       source of truth for this job
```

The SQLite database at `backend/data/lecturescribe.sqlite3` stores account
records, hashed sessions, and the owner of each job. Passwords are stored as
PBKDF2-SHA256 hashes; browser sessions use random HttpOnly cookies whose
digests are stored in SQLite. Media and generated artifacts remain in job
folders so large files are not placed in the database. The first account
created claims existing unowned local job folders once, preserving prior work.

All job APIs require a signed-in session and check ownership, including media
streaming and downloads. For HTTPS hosting, set `AUTH_COOKIE_SECURE=true` and
configure `CORS_ORIGINS` to the exact frontend origin. The current setup is
designed for this single backend instance; accounts and files are not synced
between separate installations.

Safety: job IDs are server-generated 128-bit hex and validated against a strict
pattern. Your filename is used only for its extension and for display, never as
a path. Downloads use an allow-list of five artifact kinds, so an arbitrary
filename can never be requested.

---

## 7. Tests

```powershell
pip install -r requirements-dev.txt
pytest
```

FFmpeg and Whisper are mocked, so the suite runs in seconds and needs no model
download and no API key. It covers path traversal, upload limits, atomic status
writes, SRT/TXT/JSON formatting, transcript chunking, the full pipeline via
HTTP, range requests, and the "a failed AI stage must not fail the job" rule.

We deliberately never assert on generated prose. LLM output is not
deterministic and testing it would be theatre.

---

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `/health` shows `ffmpeg: false` | FFmpeg is not on PATH. Reopen your terminal, or set full paths in `.env`. |
| Sign-in returns an origin error | Add the exact frontend URL to `CORS_ORIGINS` in `.env`, then restart the backend. |
| Browser keeps asking you to sign in | Open the frontend and API with the same host name (`localhost` or `127.0.0.1`) and sign in again. |
| Job fails at `extracting_audio` | Corrupt file, or no audio track. Try another recording. |
| First upload hangs for minutes | Whisper is downloading weights. Watch the terminal. One time only. |
| `Could not load the transcription model` | No internet for the first download, or too little RAM. Try `WHISPER_MODEL=base`. |
| Notes button says AI is not configured | `GEMINI_API_KEY` is missing from `backend/.env`. Restart after adding it. |
| Notes fail with a rate limit | Gemini free tier throttling. Wait a minute and press it again. |
| Transcription is very slow | Drop to `WHISPER_MODEL=base`, set `WHISPER_CPU_THREADS=4`, set `WHISPER_LANGUAGE=en`. |
| `No speech was detected` | The audio track is silent or music-only. |
| Frontend gets CORS errors | Add your frontend origin to `CORS_ORIGINS` in `.env`. |
| Jobs say "interrupted when the backend restarted" | Expected. Active jobs do not survive a restart; completed ones do. |

---

## 9. Module map

```
app/
  main.py           app factory, routers, error handlers
  config.py         settings, no side effects at import
  logging.py        structlog setup
  errors.py         typed errors with codes and HTTP statuses
  schemas.py        HTTP + status.json contracts
  storage.py        the ONLY module that touches the filesystem
  jobs.py           executors and every status transition
  audio.py          FFmpeg / ffprobe
  transcription.py  Faster-Whisper, lazily loaded
  transcripts.py    pure deterministic formatters
  ai.py             provider interface: Gemini or Ollama
  generation.py     notes + summary prompts and map-reduce
  api/              HTTP endpoints only
```

Dependency direction, enforced by review and by the test suite:

```
api        -> jobs, storage, transcripts, schemas, errors
jobs       -> storage, audio, transcription, transcripts, generation
generation -> ai, transcripts, schemas
ai         -> config, errors
audio      -> config, errors
storage    -> config, errors, schemas
```

Nothing below `api/` imports FastAPI. That is a hard rule, and it is verified:
every module except `main.py` and `api/*` imports cleanly with FastAPI absent.

---

## 10. Swapping to fully offline AI

Don't want to send transcript text anywhere? Install Ollama, then:

```env
AI_PROVIDER=ollama
OLLAMA_MODEL=llama3.1:8b
```

No other change. Notes quality drops noticeably and generation is slow on CPU,
but nothing leaves your machine. That is the entire point of putting the
provider behind an interface.
