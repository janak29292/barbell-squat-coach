"""Application configuration loaded from environment variables and optional .env."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

# Load .env without overriding shell-exported secrets (e.g., ~/.bashrc, ~/.zshrc, HF Secrets)
load_dotenv(PROJECT_ROOT / ".env", override=False)
load_dotenv(BASE_DIR / ".env", override=False)


SUPPORTED_GEMINI_MODELS: list[dict[str, str]] = [
    {
        "id": "gemini-3.5-flash-lite",
        "label": "Gemini 3.5 Flash-Lite (Default — Fast & reliable on free tier)",
    },
    {
        "id": "gemini-4-hydrogen",
        "label": "Gemini 4 Hydrogen (Higher reasoning; may hit free-tier spikes)",
    },
    {
        "id": "gemini-3.8-flash",
        "label": "Gemini 3.8 Flash (Full Flash; may hit free-tier spikes)",
    },
]
ALLOWED_GEMINI_MODEL_IDS: set[str] = {m["id"] for m in SUPPORTED_GEMINI_MODELS}


class Settings(BaseModel):
    """Runtime settings for the FastAPI backend."""

    gemini_api_key: str = Field(default_factory=lambda: os.environ.get("GEMINI_API_KEY", "").strip())
    gemini_model: str = Field(default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite")
    session_secret: str = Field(default_factory=lambda: os.environ.get("SESSION_SECRET", "").strip() or secrets.token_hex(32))
    session_ttl_sec: int = 4 * 3600
    max_upload_mb: int = int(os.environ.get("MAX_UPLOAD_MB", "100"))
    max_duration_sec: float = float(os.environ.get("MAX_DURATION_SEC", "60"))
    job_ttl_sec: int = int(os.environ.get("JOB_TTL_SEC", "3600"))
    target_fps: int = 30
    skill_path: Path = BASE_DIR / "skills" / "squat-assessment" / "SKILL.md"
    models_dir: Path = BASE_DIR / "models"
    jobs_dir: Path = BASE_DIR / "tmp" / "jobs"
    frontend_dist_dir: Path = PROJECT_ROOT / "frontend" / "dist"
    rate_limit_window_sec: int = 60
    rate_limit_max_uploads: int = int(os.environ.get("RATE_LIMIT_MAX_UPLOADS", "8"))

    @property
    def allowed_origins(self) -> list[str]:
        raw = os.environ.get(
            "ALLOWED_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:7860,http://127.0.0.1:7860",
        )
        origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        for env_key in ("SPACE_HOST", "RENDER_EXTERNAL_URL"):
            val = os.environ.get(env_key, "").strip().rstrip("/")
            if val:
                origin = val if val.startswith("http") else f"https://{val}"
                if origin not in origins:
                    origins.append(origin)
        return origins


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.jobs_dir.mkdir(parents=True, exist_ok=True)
    settings.models_dir.mkdir(parents=True, exist_ok=True)
    return settings
