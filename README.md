# NammaLoop – Family Voice Bridge

*No language barriers. Just family.*

**NammaLoop** is a multilingual voice-messaging platform for families. Record a voice note in one Indian language (e.g., Tamil), automatically detect the spoken language and transcribe it with **Sarvam Saaras v4**, translate it in natural family-conversation style (`modern-colloquial`) with **Sarvam Mayura v1**, and synthesize speech in the recipient's preferred language (e.g., Hindi) with **Sarvam Bulbul v4 Flash**—while preserving the original audio and transcript.

## Architecture

- **Frontend:** React 18 + Vite (`frontend/`) with Web `MediaRecorder` API, idempotency keys (`client_message_id`), live processing status polling, dual original/translated audio players (play/pause, seek, `0.5x`–`2x` speed, duration), detected language badge with manual correction, and safe message deletion.
- **Backend:** FastAPI + SQLAlchemy (async) + Alembic (`backend/`) with durable background job queue (`asyncio.Queue`), DB-backed `processing_lock` concurrency protection, and startup recovery for interrupted jobs.
- **AI Pipeline (Sarvam AI):**
  - **STT:** `saaras:v4` (`transcribe` mode, auto-detect language + confidence; Batch API for >30s recordings)
  - **Translation:** `mayura:v1` (`modern-colloquial` mode, sentence-boundary chunking ≤1,000 chars)
  - **TTS:** `bulbul:v4-flash` (verified language-specific persona IDs, sentence chunking ≤2,500 chars + WAV concatenation)
- **Database & Storage:** SQLite (`backend/nammaloop.db`, with optional PostgreSQL support) + protected local audio storage (`backend/storage/`) outside the web root.

## Prerequisites

- Python 3.11+
- Node.js 20+
- A **Sarvam AI API Key** from the [Sarvam AI Dashboard](https://dashboard.sarvam.ai/)

## Setup & Running (Windows PowerShell)

### 1. Environment Configuration

Copy the example files and set your `SARVAM_API_KEY`:

```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```

Edit `backend\.env` (never commit this file):
```env
DATABASE_URL=sqlite+aiosqlite:///./nammaloop.db
SECRET_KEY=replace-with-a-secure-random-secret
SARVAM_API_KEY=your_sarvam_api_key_here
FRONTEND_ORIGIN=http://localhost:5173
```

### 2. Database Setup & Backup

Back up the SQLite database before schema changes and verify integrity:

```powershell
Copy-Item backend\nammaloop.db "backend\nammaloop.db.backup-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
cd backend
.\venv\Scripts\python.exe -c "import sqlite3; print(sqlite3.connect('nammaloop.db').execute('PRAGMA integrity_check;').fetchone()[0])"
.\venv\Scripts\python.exe -m alembic upgrade head
```

### 3. Backend Installation & Execution

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate
pip install -r requirements.txt
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Startup logs confirm key loading without exposing its value: `[startup] SARVAM_API_KEY loaded (len=...)`.
Swagger API docs: `http://localhost:8000/docs`.

### 4. Frontend Installation & Execution

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

## Running Tests

**Backend (pytest):**
```powershell
cd backend
.\venv\Scripts\Activate
pytest -v
```

**Frontend (Vitest):**
```powershell
cd frontend
npm test
```

## Sarvam AI Configuration & Limits

- **Saaras v4 (`saaras:v4`):** Auto-detects spoken language when `language_code` is omitted or `"unknown"`. REST supports up to 30 seconds; longer recordings automatically route to Sarvam's Batch STT API (up to 2 hours/file).
- **Mayura v1 (`mayura:v1`):** Uses `mode="modern-colloquial"`. Transcripts >1,000 characters are split at sentence boundaries and joined in order.
- **Bulbul v4 Flash (`bulbul:v4-flash`):** Uses verified persona IDs (`aparna_hi_customer`, `gokul_ta_narration`, `simran_en_customer`, etc.). Texts >2,500 characters are chunked and combined into a single valid WAV.

## Troubleshooting

- **403 `invalid_api_key_error`:** Check `SARVAM_API_KEY` in `backend/.env` and restart the backend.
- **402 `insufficient_quota_error`:** Sarvam credits are exhausted; top up your Sarvam dashboard balance.
- **429 `rate_limit_exceeded_error` / `model_rate_limit_exceeded_error`:** Wait briefly and retry the message from the UI (`Retry AI Processing`).
- **Microphone permission denied:** Allow microphone access for `http://localhost:5173` in your browser site settings.

## Demo Workflow

1. Register **User A** with Tamil (`ta-IN`) as preferred language.
2. Register **User B** with Hindi (`hi-IN`) as preferred language.
3. User A creates a family group and generates an invite code; User B joins via the code.
4. User A records a Tamil voice message (≤30 seconds) and sends it.
5. Observe status progression: `uploaded` → `transcribing` → `translating` → `synthesizing` → `completed`.
6. User B sees the Hindi translation (`Translated · Hindi`) and plays the Hindi audio (with seek and `0.5x`–`2x` speed controls).
7. User B clicks **Show Original · Tamil** to view the original Tamil transcript and play the original Tamil audio.
8. Verify original audio and transcript remain preserved, and persist across a backend restart.
