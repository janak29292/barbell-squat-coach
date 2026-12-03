"""Unit tests for security controls, dynamic skill loader, and rep segmentation."""

from __future__ import annotations

import asyncio
import math

import httpx

from app.config import get_settings
from app.main import app
from app.models import BarbellPoint, LandmarkPoint, VideoSuitability
from app.reps import assemble_frame_telemetry, segment_repetitions
from app.security import validate_video_magic_bytes
from app.skill_loader import load_skill
from app.video import ProbeMetadata


def _request(method: str, path: str, **kwargs) -> httpx.Response:
    async def _run() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost:5173") as ac:
            return await ac.request(method, path, **kwargs)

    return asyncio.run(_run())


def test_health_endpoint() -> None:
    resp = _request("GET", "/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["gemini_model"] == "gemini-3.5-flash-lite"
    model_ids = [m["id"] for m in data["supported_models"]]
    assert "gemini-4-hydrogen" in model_ids
    assert "gemini-3.8-flash" in model_ids
    assert "gemini-3.5-flash-lite" in model_ids


def test_unauthorized_api_access_blocked() -> None:
    # Missing session token and missing Origin header on POST /api/analyze
    resp = _request("POST", "/api/analyze", files={"file": ("test.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4")})
    assert resp.status_code in (401, 403)

    # Disallowed cross-origin on POST /api/analyze
    sess = _request("GET", "/api/session").json()
    bad = _request(
        "POST",
        "/api/analyze",
        headers={"Origin": "https://evil-attacker.example", "X-App-Session": sess["session_token"]},
        files={"file": ("test.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4")},
    )
    assert bad.status_code == 403


def test_disallowed_model_rejected() -> None:
    sess = _request("GET", "/api/session").json()
    bad = _request(
        "POST",
        "/api/analyze",
        headers={"Origin": "http://localhost:5173", "X-App-Session": sess["session_token"]},
        data={"model": "gemini-4-argon"},
        files={"file": ("test.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4")},
    )
    assert bad.status_code == 400


def test_cross_session_job_isolation() -> None:
    s1 = _request("GET", "/api/session").json()["session_token"]
    s2 = _request("GET", "/api/session").json()["session_token"]
    assert s1 != s2
    r = _request("GET", "/api/jobs/nonexistent123/result", headers={"X-App-Session": s1})
    assert r.status_code == 404


def test_magic_bytes_validation() -> None:
    assert validate_video_magic_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00") == "mp4"
    assert validate_video_magic_bytes(b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00") == "mov"
    assert validate_video_magic_bytes(b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81") == "webm"
    try:
        validate_video_magic_bytes(b"#!/bin/bash\nrm -rf /")
        assert False, "Expected HTTPException for non-video payload"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400


def test_dynamic_skill_loader() -> None:
    settings = get_settings()
    skill = load_skill(settings.skill_path)
    assert "Ref pp." in skill.content
    assert len(skill.sha256_short) == 12


def test_synthetic_rep_segmentation() -> None:
    fps = 30.0
    total_frames = 120
    probe = ProbeMetadata(width=720, height=1280, duration_sec=4.0, fps=fps, rotation=0, codec="h264")
    suitability = VideoSuitability(width=720, height=1280, fps=fps, duration_sec=4.0, total_frames=total_frames)

    parsed = []
    bar_pts = []
    for i in range(total_frames):
        # Smooth 1-rep squat dipping around frame 60
        phase = math.exp(-((i - 60) ** 2) / (2 * 14.0**2))
        hip_y = 0.45 + 0.24 * phase
        sh_y = 0.22 + 0.22 * phase
        sh_x = 0.48 + 0.08 * phase
        lms = {
            "nose": LandmarkPoint(x=sh_x + 0.04, y=sh_y - 0.08, visibility=0.95, status="observed"),
            "ear": LandmarkPoint(x=sh_x + 0.02, y=sh_y - 0.09, visibility=0.92, status="observed"),
            "shoulder": LandmarkPoint(x=sh_x, y=sh_y, visibility=0.96, status="observed"),
            "hip": LandmarkPoint(x=0.45 - 0.04 * phase, y=hip_y, visibility=0.95, status="observed"),
            "knee": LandmarkPoint(x=0.56, y=0.66, visibility=0.94, status="observed"),
            "ankle": LandmarkPoint(x=0.50, y=0.86, visibility=0.95, status="observed"),
            "heel": LandmarkPoint(x=0.47, y=0.90, visibility=0.93, status="observed"),
            "foot_index": LandmarkPoint(x=0.55, y=0.90, visibility=0.93, status="observed"),
        }
        parsed.append(
            {
                "frame_index": i,
                "timestamp_sec": round(i / fps, 3),
                "active_side": "right",
                "landmarks": lms,
                "midfoot": LandmarkPoint(x=0.51, y=0.90, visibility=0.93, status="observed"),
                "torso_angle_deg": round(82.0 - 35.0 * phase, 2),
                "knee_angle_deg": 90.0,
                "hip_angle_deg": 80.0,
                "facing_dir": 1,
            }
        )
        bar_pts.append(BarbellPoint(x=0.51, y=sh_y - 0.01, confidence=0.9, status="observed", method="hough_plate"))

    frames, suitability = assemble_frame_telemetry(parsed, bar_pts, suitability)
    reps = segment_repetitions(frames, probe, suitability)
    assert len(reps) == 1
    assert 55 <= reps[0].bottom_frame <= 65
    assert reps[0].hip_below_knee_px_at_bottom is not None
    assert reps[0].hip_below_knee_px_at_bottom > 0
