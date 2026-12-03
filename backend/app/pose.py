"""MediaPipe PoseLandmarker tracking, active-side selection, and suitability checks."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, Literal, Optional

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from app.models import LandmarkPoint, PointStatus, VideoSuitability
from app.video import ProbeMetadata

# MediaPipe 33-landmark indices
_LANDMARK_INDEX = {
    "nose": 0,
    "left_ear": 7,
    "right_ear": 8,
    "left_shoulder": 11,
    "right_shoulder": 12,
    "left_hip": 23,
    "right_hip": 24,
    "left_knee": 25,
    "right_knee": 26,
    "left_ankle": 27,
    "right_ankle": 28,
    "left_heel": 29,
    "right_heel": 30,
    "left_foot_index": 31,
    "right_foot_index": 32,
}

_OBSERVED_THRESHOLD = 0.65
_ESTIMATED_THRESHOLD = 0.35

DEFAULT_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_full/float16/latest/pose_landmarker_full.task"
)


def classify_visibility(vis: float) -> PointStatus:
    if vis >= _OBSERVED_THRESHOLD:
        return "observed"
    if vis >= _ESTIMATED_THRESHOLD:
        return "estimated"
    return "occluded"


def _compute_angle_deg(p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]) -> float:
    """Interior angle at p2 formed by p1-p2-p3 in degrees."""
    v1 = np.array([p1[0] - p2[0], p1[1] - p2[1]], dtype=float)
    v2 = np.array([p3[0] - p2[0], p3[1] - p2[1]], dtype=float)
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-6 or n2 < 1e-6:
        return 0.0
    cos_a = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
    return round(math.degrees(math.acos(cos_a)), 2)


def _compute_torso_horizontal_deg(shoulder: tuple[float, float], hip: tuple[float, float]) -> float:
    """Angle of torso plane relative to horizontal floor (0=horizontal, 90=vertical)."""
    dx = abs(shoulder[0] - hip[0])
    dy = abs(hip[1] - shoulder[1])
    return round(math.degrees(math.atan2(dy, dx)), 2)


def _select_active_side(raw_frames: list[Optional[list]]) -> Literal["left", "right"]:
    """Pick whichever body side has higher average visibility across hip/knee/ankle/shoulder."""
    scores = {"left": 0.0, "right": 0.0}
    counts = {"left": 0, "right": 0}
    for lms in raw_frames:
        if not lms:
            continue
        for side in ("left", "right"):
            vis_sum = sum(
                float(getattr(lms[_LANDMARK_INDEX[f"{side}_{part}"]], "visibility", 0.0))
                for part in ("shoulder", "hip", "knee", "ankle")
            )
            scores[side] += vis_sum
            counts[side] += 4
    left_avg = scores["left"] / max(counts["left"], 1)
    right_avg = scores["right"] / max(counts["right"], 1)
    return "left" if left_avg >= right_avg else "right"


def resolve_pose_model_path(models_dir: Path) -> Path:
    """Return path to PoseLandmarker .task file, giving clear setup instructions if missing."""
    for name in ("pose_landmarker_full.task", "pose_landmarker_heavy.task", "pose_landmarker_lite.task"):
        candidate = models_dir / name
        if candidate.exists() and candidate.stat().st_size > 100_000:
            return candidate
    raise FileNotFoundError(
        f"MediaPipe PoseLandmarker model not found in {models_dir}. "
        f"Download pose_landmarker_full.task from {DEFAULT_MODEL_URL} into {models_dir / 'pose_landmarker_full.task'}."
    )


def extract_pose_sequence(
    video_path: Path,
    models_dir: Path,
    probe: ProbeMetadata,
    on_progress: Optional[Callable[[int, int, Optional[str]], None]] = None,
) -> tuple[list[dict], VideoSuitability]:
    """Run MediaPipe PoseLandmarker in VIDEO mode and compute side-view suitability diagnostics."""
    model_path = resolve_pose_model_path(models_dir)
    base_options = mp_python.BaseOptions(model_asset_path=str(model_path))
    options = mp_vision.PoseLandmarkerOptions(
        base_options=base_options,
        running_mode=mp_vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.45,
        min_pose_presence_confidence=0.45,
        min_tracking_confidence=0.45,
    )

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Failed to open normalized video: {video_path}")

    total_est = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or max(1, int(probe.duration_sec * probe.fps))
    raw_landmarks: list[Optional[list]] = []
    frame_times_sec: list[float] = []
    bg_motion_samples: list[float] = []
    prev_gray_corners: Optional[np.ndarray] = None
    early_framing_warned = False

    with mp_vision.PoseLandmarker.create_from_options(options) as landmarker:
        idx = 0
        last_ts_ms = -1
        while True:
            ok, frame_bgr = cap.read()
            if not ok:
                break

            ts_ms = int(round((idx / max(probe.fps, 1.0)) * 1000.0))
            if ts_ms <= last_ts_ms:
                ts_ms = last_ts_ms + 1
            last_ts_ms = ts_ms

            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
            res = landmarker.detect_for_video(mp_image, ts_ms)
            lms = res.pose_landmarks[0] if res.pose_landmarks else None
            raw_landmarks.append(lms)
            frame_times_sec.append(round(ts_ms / 1000.0, 3))

            # Sample background corner patch motion every 5 frames to detect handheld camera pan
            if idx % 5 == 0:
                gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
                h_g, w_g = gray.shape
                border = np.concatenate([gray[: max(20, h_g // 10), :].ravel(), gray[-max(20, h_g // 10) :, :].ravel()])
                if prev_gray_corners is not None and prev_gray_corners.shape == border.shape:
                    diff = float(np.mean(np.abs(border.astype(np.float32) - prev_gray_corners.astype(np.float32))))
                    bg_motion_samples.append(diff)
                prev_gray_corners = border

            warning_msg = None
            if not early_framing_warned and idx == min(15, max(5, total_est // 8)):
                early_framing_warned = True
                if not lms:
                    warning_msg = "Early check: lifter pose not clearly detected in opening frames."
                else:
                    ys = [lms[i].y for i in (0, 11, 12, 23, 24, 29, 30, 31, 32)]
                    if min(ys) < 0.02 or max(ys) > 0.98:
                        warning_msg = "Early check: head or shoe soles are very close to or cropped by frame edge."

            if on_progress and (idx % 10 == 0 or warning_msg):
                on_progress(idx + 1, total_est, warning_msg)
            idx += 1

    cap.release()
    total_frames = len(raw_landmarks)
    if total_frames == 0:
        raise ValueError("Video contained zero readable frames.")

    active_side = _select_active_side(raw_landmarks)
    other_side: Literal["left", "right"] = "right" if active_side == "left" else "left"

    parsed_frames: list[dict] = []
    occluded_count = 0
    total_landmark_slots = 0
    edge_clip_frames = 0
    hip_spreads: list[float] = []
    torso_lengths: list[float] = []

    for f_idx, lms in enumerate(raw_landmarks):
        if not lms:
            parsed_frames.append(
                {
                    "frame_index": f_idx,
                    "timestamp_sec": frame_times_sec[f_idx],
                    "active_side": active_side,
                    "landmarks": {},
                    "midfoot": None,
                    "torso_angle_deg": None,
                    "knee_angle_deg": None,
                    "hip_angle_deg": None,
                    "facing_dir": 1,
                }
            )
            occluded_count += 7
            total_landmark_slots += 7
            continue

        frame_lms: dict[str, LandmarkPoint] = {}
        for key in ("ear", "shoulder", "hip", "knee", "ankle", "heel", "foot_index"):
            lm = lms[_LANDMARK_INDEX[f"{active_side}_{key}"]]
            vis = float(getattr(lm, "visibility", 0.0))
            status = classify_visibility(vis)
            if status == "occluded":
                occluded_count += 1
            total_landmark_slots += 1
            x_clamped = float(np.clip(lm.x, 0.0, 1.0))
            y_clamped = float(np.clip(lm.y, 0.0, 1.0))
            frame_lms[key] = LandmarkPoint(
                x=round(x_clamped, 5),
                y=round(y_clamped, 5),
                visibility=round(vis, 3),
                status=status,
            )

        nose_lm = lms[_LANDMARK_INDEX["nose"]]
        nose_vis = float(getattr(nose_lm, "visibility", 0.0))
        frame_lms["nose"] = LandmarkPoint(
            x=round(float(np.clip(nose_lm.x, 0.0, 1.0)), 5),
            y=round(float(np.clip(nose_lm.y, 0.0, 1.0)), 5),
            visibility=round(nose_vis, 3),
            status=classify_visibility(nose_vis),
        )

        # Check framing clipping for key vertical extremes
        if any(
            frame_lms[k].y < 0.015 or frame_lms[k].y > 0.985
            for k in ("nose", "heel", "foot_index")
            if frame_lms[k].status != "occluded"
        ):
            edge_clip_frames += 1

        # Measure left/right hip horizontal spread relative to torso length to spot non-side-view angles
        sh = frame_lms["shoulder"]
        hp = frame_lms["hip"]
        torso_len = math.hypot((sh.x - hp.x) * probe.width, (sh.y - hp.y) * probe.height)
        if torso_len > 15:
            torso_lengths.append(torso_len)
            other_hip = lms[_LANDMARK_INDEX[f"{other_side}_hip"]]
            hip_dx_px = abs(hp.x - float(other_hip.x)) * probe.width
            hip_spreads.append(hip_dx_px / torso_len)

        # Midfoot estimate = midpoint of heel & foot_index
        heel, toe = frame_lms["heel"], frame_lms["foot_index"]
        midfoot: Optional[LandmarkPoint] = None
        if heel.status != "occluded" and toe.status != "occluded":
            mid_vis = min(heel.visibility, toe.visibility)
            midfoot = LandmarkPoint(
                x=round((heel.x + toe.x) / 2.0, 5),
                y=round((heel.y + toe.y) / 2.0, 5),
                visibility=round(mid_vis, 3),
                status="estimated" if (heel.status == "estimated" or toe.status == "estimated") else "observed",
            )

        facing_dir = 1 if toe.x >= heel.x else -1

        sh_px = (sh.x * probe.width, sh.y * probe.height)
        hp_px = (hp.x * probe.width, hp.y * probe.height)
        kn = frame_lms["knee"]
        ak = frame_lms["ankle"]
        kn_px = (kn.x * probe.width, kn.y * probe.height)
        ak_px = (ak.x * probe.width, ak.y * probe.height)

        torso_angle = _compute_torso_horizontal_deg(sh_px, hp_px) if sh.status != "occluded" and hp.status != "occluded" else None
        hip_angle = _compute_angle_deg(sh_px, hp_px, kn_px) if all(frame_lms[k].status != "occluded" for k in ("shoulder", "hip", "knee")) else None
        knee_angle = _compute_angle_deg(hp_px, kn_px, ak_px) if all(frame_lms[k].status != "occluded" for k in ("hip", "knee", "ankle")) else None

        parsed_frames.append(
            {
                "frame_index": f_idx,
                "timestamp_sec": frame_times_sec[f_idx],
                "active_side": active_side,
                "landmarks": frame_lms,
                "midfoot": midfoot,
                "torso_angle_deg": torso_angle,
                "knee_angle_deg": knee_angle,
                "hip_angle_deg": hip_angle,
                "facing_dir": facing_dir,
            }
        )

    occlusion_ratio = round(occluded_count / max(total_landmark_slots, 1), 3)
    avg_hip_spread = float(np.median(hip_spreads)) if hip_spreads else 0.0
    side_profile_score = round(float(np.clip(1.0 - max(0.0, avg_hip_spread - 0.14) / 0.35, 0.0, 1.0)), 2)
    avg_bg_motion = float(np.mean(bg_motion_samples)) if bg_motion_samples else 0.0
    camera_stationary = avg_bg_motion < 6.5

    warnings: list[str] = []
    framing_ok = True
    if edge_clip_frames > total_frames * 0.2:
        framing_ok = False
        warnings.append("Head or feet touch/exit the frame border in >20% of frames; midfoot/gaze confidence reduced.")
    if side_profile_score < 0.55:
        warnings.append("Camera appears oblique (not a pure side profile); horizontal bar drift and depth plane carry higher perspective error.")
    if not camera_stationary:
        warnings.append("Camera motion/shake detected; vertical bar-path plumb line against the floor is less reliable.")
    if occlusion_ratio > 0.25:
        warnings.append(f"High landmark occlusion ({occlusion_ratio:.0%} of joint samples low-visibility).")

    suitability = VideoSuitability(
        width=probe.width,
        height=probe.height,
        fps=probe.fps,
        duration_sec=probe.duration_sec,
        total_frames=total_frames,
        rotation_applied=probe.rotation,
        active_side=active_side,
        framing_ok=framing_ok,
        camera_stationary=camera_stationary,
        camera_drift_norm=round(avg_bg_motion, 2),
        side_profile_score=side_profile_score,
        occlusion_ratio=occlusion_ratio,
        barbell_tracking_ratio=0.0,
        warnings=warnings,
    )
    return parsed_frames, suitability
