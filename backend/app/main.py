"""FastAPI application: security, upload pipeline, SSE progress/thinking stream, and SPA hosting."""

from __future__ import annotations

import gc
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.assessor import run_gemini_assessment
from app.barbell import track_barbell_path
from app.config import ALLOWED_GEMINI_MODEL_IDS, SUPPORTED_GEMINI_MODELS, get_settings
from app.jobs import JobManager, JobRecord
from app.models import AnalysisResult
from app.pose import DEFAULT_MODEL_URL, extract_pose_sequence, resolve_pose_model_path
from app.reps import assemble_frame_telemetry, extract_keyframe_snapshots, segment_repetitions
from app.security import (
    SESSION_COOKIE_NAME,
    SlidingWindowRateLimiter,
    create_session_token,
    get_client_ip,
    require_authenticated_session,
    validate_video_magic_bytes,
    verify_request_origin,
)
from app.skill_loader import load_skill
from app.video import normalize_video

settings = get_settings()
job_manager = JobManager(jobs_dir=settings.jobs_dir, ttl_sec=settings.job_ttl_sec)
rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.rate_limit_max_uploads,
    window_sec=settings.rate_limit_window_sec,
)
executor = ThreadPoolExecutor(max_workers=1)

app = FastAPI(title="AI Squat Analysis API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-App-Session", "Authorization"],
)


def _process_job(job: JobRecord, raw_video_path: Path, model_name: str) -> None:
    """Execute normalization -> pose -> barbell -> reps -> skill-driven Gemini assessment."""
    try:
        norm_path = job.job_dir / "normalized.mp4"
        job_manager.emit(
            job,
            event_type="stage",
            stage="normalizing",
            message="Inspecting container & normalizing video stream...",
            progress_pct=8.0,
        )
        probe = normalize_video(
            raw_video_path,
            norm_path,
            target_fps=settings.target_fps,
            max_duration_sec=settings.max_duration_sec,
            on_status=lambda msg: job_manager.emit(
                job, event_type="stage", stage="normalizing", message=msg, progress_pct=16.0
            ),
        )
        job.video_path = norm_path
        raw_video_path.unlink(missing_ok=True)

        job_manager.emit(
            job,
            event_type="stage",
            stage="tracking_pose",
            message="Initializing MediaPipe PoseLandmarker...",
            progress_pct=20.0,
        )

        def on_pose_progress(done: int, total: int, warn: Optional[str]) -> None:
            pct = 20.0 + (done / max(total, 1)) * 28.0
            msg = warn or f"Extracting body landmarks: {done} / {total} frames"
            job_manager.emit(
                job,
                event_type="warning" if warn else "progress",
                stage="tracking_pose",
                message=msg,
                progress_pct=pct,
            )

        parsed_frames, suitability = extract_pose_sequence(
            norm_path,
            settings.models_dir,
            probe,
            on_progress=on_pose_progress,
        )

        job_manager.emit(
            job,
            event_type="stage",
            stage="tracking_barbell",
            message=f"Pose ready (active side: {suitability.active_side}). Locating barbell...",
            progress_pct=50.0,
            data={"suitability": suitability.model_dump()},
        )

        def on_bar_progress(done: int, total: int, msg: str) -> None:
            pct = 50.0 + (done / max(total, 1)) * 20.0
            job_manager.emit(job, event_type="progress", stage="tracking_barbell", message=msg, progress_pct=pct)

        barbell_points = track_barbell_path(norm_path, parsed_frames, probe, on_progress=on_bar_progress)

        job_manager.emit(
            job,
            event_type="stage",
            stage="segmenting_reps",
            message="Computing biomechanical metrics and segmenting repetitions...",
            progress_pct=72.0,
        )
        frames, suitability = assemble_frame_telemetry(parsed_frames, barbell_points, suitability)
        reps = segment_repetitions(frames, probe, suitability)
        rep_times = ", ".join(f"Rep {r.rep_number} @ {r.bottom_sec:.2f}s" for r in reps) or "0 clear repetitions detected"
        job_manager.emit(
            job,
            event_type="stage",
            stage="segmenting_reps",
            message=f"Segmentation complete: {rep_times}",
            progress_pct=78.0,
            data={"reps_detected": len(reps)},
        )

        keyframes = extract_keyframe_snapshots(norm_path, reps, frames)
        skill = load_skill(settings.skill_path)

        job_manager.emit(
            job,
            event_type="stage",
            stage="assessing_with_skill",
            message=f"Running AI assessment ({model_name}) against SKILL.md ({skill.sha256_short})...",
            progress_pct=82.0,
        )

        assessment, actual_model = run_gemini_assessment(
            settings=settings,
            skill=skill,
            suitability=suitability,
            reps=reps,
            frames=frames,
            keyframes=keyframes,
            model_name=model_name,
            on_thinking=lambda chunk: job_manager.emit(
                job,
                event_type="thinking",
                stage="assessing_with_skill",
                message=chunk,
            ),
            on_step=lambda step_msg: job_manager.emit(
                job,
                event_type="step",
                stage="assessing_with_skill",
                message=step_msg,
                progress_pct=92.0,
            ),
        )

        result = AnalysisResult(
            job_id=job.job_id,
            suitability=suitability,
            reps=reps,
            frames=frames,
            assessment=assessment,
            skill_version_hash=skill.sha256_short,
            model_used=actual_model,
        )
        job_manager.complete(job, result)
    except Exception as exc:
        job_manager.fail(job, stage=job.stage, error_message=str(exc))
    finally:
        gc.collect()


@app.get("/api/health")
def health_check() -> dict:
    pose_ready = True
    pose_note = "ready"
    try:
        resolve_pose_model_path(settings.models_dir)
    except FileNotFoundError:
        pose_ready = False
        pose_note = f"Missing pose_landmarker_full.task (download from {DEFAULT_MODEL_URL})"

    return {
        "status": "ok",
        "gemini_configured": bool(settings.gemini_api_key),
        "gemini_model": settings.gemini_model,
        "supported_models": SUPPORTED_GEMINI_MODELS,
        "pose_model_ready": pose_ready,
        "pose_model_note": pose_note,
    }


@app.get("/api/session")
def issue_session(request: Request, response: Response) -> dict:
    """Issue a short-lived HMAC-signed session token for browser API calls."""
    verify_request_origin(request, settings, require_header=False)
    token, _, exp = create_session_token(settings)
    is_https = (request.headers.get("x-forwarded-proto") or request.url.scheme) == "https"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=settings.session_ttl_sec,
    )
    return {"session_token": token, "expires_at": exp}


@app.get("/api/skill")
def get_active_skill(session_id: str = Depends(require_authenticated_session)) -> dict:
    """Return the live document-derived SKILL.md content for transparency."""
    _ = session_id
    skill = load_skill(settings.skill_path)
    return {
        "sha256_short": skill.sha256_short,
        "path": "backend/skills/squat-assessment/SKILL.md",
        "content": skill.content,
    }


@app.post("/api/analyze")
async def start_analysis(
    request: Request,
    file: UploadFile = File(...),
    model: Optional[str] = Form(default=None),
    session_id: str = Depends(require_authenticated_session),
) -> JSONResponse:
    """Validate upload, create session-bound job, and launch background analysis."""
    client_ip = get_client_ip(request)
    rate_limiter.check(f"{client_ip}:{session_id}")

    selected_model = (model or settings.gemini_model).strip()
    if selected_model not in ALLOWED_GEMINI_MODEL_IDS and selected_model != settings.gemini_model:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported model '{selected_model}'. Allowed models: {', '.join(sorted(ALLOWED_GEMINI_MODEL_IDS))}.",
        )

    ext = Path(file.filename or "upload.mp4").suffix.lower()
    if ext not in {".mp4", ".mov", ".webm", ".m4v"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file extension. Allowed formats: MP4, MOV, WebM.",
        )

    max_bytes = settings.max_upload_mb * 1024 * 1024
    head = await file.read(64)
    container = validate_video_magic_bytes(head)

    job = job_manager.create_job(session_id=session_id)
    raw_path = job.job_dir / f"upload.{container}"
    total_written = len(head)

    try:
        with raw_path.open("wb") as out:
            out.write(head)
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds {settings.max_upload_mb} MB limit.",
                    )
                out.write(chunk)
    except Exception:
        shutil.rmtree(job.job_dir, ignore_errors=True)
        raise
    finally:
        await file.close()

    job_manager.emit(
        job,
        event_type="stage",
        stage="validating",
        message=f"Upload verified ({total_written / (1024 * 1024):.1f} MB, {container.upper()} container · model {selected_model}). Queuing pipeline...",
        progress_pct=4.0,
    )
    executor.submit(_process_job, job, raw_path, selected_model)
    return JSONResponse({"job_id": job.job_id}, status_code=status.HTTP_202_ACCEPTED)


@app.get("/api/jobs/{job_id}/events")
async def stream_job_events(
    job_id: str,
    session_id: str = Depends(require_authenticated_session),
) -> StreamingResponse:
    job = job_manager.get_job(job_id, session_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found or unauthorized.")
    return StreamingResponse(
        job_manager.subscribe(job),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/jobs/{job_id}/result")
def get_job_result(
    job_id: str,
    session_id: str = Depends(require_authenticated_session),
) -> dict:
    job = job_manager.get_job(job_id, session_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found or unauthorized.")
    if job.status == "failed":
        return {"status": "failed", "error": job.error, "stage": job.stage}
    if not job.result:
        return {"status": job.status, "stage": job.stage, "progress_pct": job.progress_pct}
    return {"status": "completed", "result": job.result.model_dump()}


@app.get("/api/jobs/{job_id}/video")
def get_job_video(
    job_id: str,
    session_id: str = Depends(require_authenticated_session),
) -> FileResponse:
    job = job_manager.get_job(job_id, session_id)
    if not job or not job.video_path or not job.video_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Normalized video not found.")
    return FileResponse(path=job.video_path, media_type="video/mp4", filename="squat_normalized.mp4")


# Serve built ReactJS SPA when frontend/dist exists (Docker / HF Spaces single-origin mode)
if settings.frontend_dist_dir.exists() and (settings.frontend_dist_dir / "index.html").exists():
    assets_dir = settings.frontend_dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found.")
        candidate = settings.frontend_dist_dir / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(settings.frontend_dist_dir / "index.html")
