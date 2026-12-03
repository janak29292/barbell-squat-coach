# Barbell Squat Side-View Coach

A consumer-facing AI squat analysis application that accepts a side-view barbell squat video, tracks body landmarks and barbell path with explicit observed-vs-estimated uncertainty handling, and assesses every repetition strictly against an externalized, document-derived agent skill ([backend/skills/squat-assessment/SKILL.md](backend/skills/squat-assessment/SKILL.md)).

## Architecture & Critical Path

```
User Upload (MP4/MOV/WebM, ≤60s, ≤100MB)
  │  [Security: Origin check + HMAC X-App-Session + rate limit + magic-byte validation]
  ▼
FFmpeg Normalization (backend/app/video.py)
  │  [Bakes mobile rotation into pixels, deterministic 30fps, strips audio]
  ▼
Computer Vision Telemetry (backend/app/pose.py, barbell.py, reps.py)
  │  ├─ MediaPipe PoseLandmarker (observed vs. estimated vs. occluded)
  │  ├─ Barbell plate/sleeve tracker (Hough + LK optical flow, breaks on occlusion)
  │  └─ Rep segmentation + keyframe JPEG snapshots
  ▼
Skill-Driven Gemini Agent (backend/app/skill_loader.py + assessor.py)
  │  [Reads SKILL.md fresh on every run; streams live thinking + structured JSON]
  ▼
Interactive ReactJS UI (frontend/src/)
     [SSE progress + live thinking log, synchronized <video> + <canvas> overlays,
      clickable timestamp findings, and live "Inspect Active Skill" drawer]
```

## Required Environment Variables

See `.env.example` (never commit `.env` or secret values):

- `GEMINI_API_KEY` — **Required** for AI assessment (free key at Google AI Studio: `aistudio.google.com`).
- `GEMINI_MODEL` — Optional default model (default: `gemini-4-hydrogen`; UI dropdown also allows `gemini-3.8-flash` and `gemini-3.5-flash-lite`).
- `SESSION_SECRET` — Strongly recommended in production for signing ephemeral session tokens (auto-generated ephemerally if omitted locally).
- `ALLOWED_ORIGINS` — Comma-separated CORS/Origin allowlist (automatically includes `RENDER_EXTERNAL_URL` / `SPACE_HOST` when deployed).

## Local Setup & Launch

### 1. Backend (Python 3.12 + FFmpeg)
```powershell
# From repo root
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Download MediaPipe PoseLandmarker model bundle (~9 MB)
New-Item -ItemType Directory -Force -Path backend\models | Out-Null
Invoke-WebRequest -Uri "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task" -OutFile "backend\models\pose_landmarker_full.task"

# Set your API key (PowerShell example; on Linux/macOS use export GEMINI_API_KEY=...)
$env:GEMINI_API_KEY="your_google_ai_studio_key"

# Start FastAPI backend
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 2. Frontend (ReactJS + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. (In production/Docker mode, build `frontend` with `npm run build` and FastAPI serves both the UI and `/api/*` from one origin.)

## Deploying on Render (Free Forever, No Credit Card)

1. Push this repository to GitHub (`.gitignore` excludes `AI_Engineer_Hiring_Assignment.pdf`, `jd.md`, `.env`, and downloaded binaries).
2. On [render.com](https://render.com) (sign in with GitHub — no credit card required), click **New → Blueprint** (uses `render.yaml`) or **New → Web Service** with **Language = Docker** and **Instance Type = Free ($0/month)**.
3. Set `GEMINI_API_KEY` in Render's **Environment** tab (`SESSION_SECRET` auto-generates via `render.yaml`).
4. Render builds `Dockerfile` and serves the single-origin React + FastAPI app. *(Free services sleep after 15 minutes of inactivity and take ~30–60s to wake on the first request.)*

## Hot-Swapping Rules During Review

Edit `backend/skills/squat-assessment/SKILL.md` and run a new analysis (or click **Inspect Active Skill** in the top bar). `skill_loader.py` reads `SKILL.md` fresh from disk on every run and stamps the assessment with the updated `sha256` hash.
