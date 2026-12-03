"""Repetition segmentation, biomechanical telemetry extraction, and keyframe snapshots."""

from __future__ import annotations

import base64
import math
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from scipy.signal import find_peaks, savgol_filter

from app.models import BarbellPoint, FrameTelemetry, RepMetrics, VideoSuitability
from app.video import ProbeMetadata


def _smooth_series(values: list[Optional[float]], window: int = 9) -> np.ndarray:
    """Linearly interpolate gaps and smooth with Savitzky-Golay (or moving mean fallback)."""
    arr = np.array([np.nan if v is None else float(v) for v in values], dtype=float)
    n = len(arr)
    valid_idx = np.where(~np.isnan(arr))[0]
    if len(valid_idx) < 3:
        return np.zeros(n, dtype=float)
    interp = np.interp(np.arange(n), valid_idx, arr[valid_idx])
    w = min(window, n if n % 2 == 1 else max(1, n - 1))
    if w >= 5:
        return savgol_filter(interp, window_length=w, polyorder=2)
    return interp


def assemble_frame_telemetry(
    parsed_frames: list[dict],
    barbell_points: list[BarbellPoint],
    suitability: VideoSuitability,
) -> tuple[list[FrameTelemetry], VideoSuitability]:
    """Merge pose landmarks and barbell points into per-frame biomechanical telemetry."""
    frames_out: list[FrameTelemetry] = []
    tracked_bar = sum(1 for b in barbell_points if b.status != "occluded")
    suitability.barbell_tracking_ratio = round(tracked_bar / max(len(barbell_points), 1), 3)
    if suitability.barbell_tracking_ratio < 0.6:
        suitability.warnings.append(
            f"Barbell tracked reliably in only {suitability.barbell_tracking_ratio:.0%} of frames; bar-path conclusions carry uncertainty."
        )

    w, h = suitability.width, suitability.height
    for f_data, bar in zip(parsed_frames, barbell_points):
        lms = f_data["landmarks"]
        midfoot = f_data["midfoot"]
        facing_dir = f_data.get("facing_dir", 1)

        hip_below_knee_px: Optional[float] = None
        if "hip" in lms and "knee" in lms and lms["hip"].status != "occluded" and lms["knee"].status != "occluded":
            hip_below_knee_px = round((lms["hip"].y - lms["knee"].y) * h, 1)

        bar_midfoot_offset_norm: Optional[float] = None
        if bar.status != "occluded" and bar.x is not None and midfoot is not None and midfoot.status != "occluded":
            heel, toe = lms.get("heel"), lms.get("foot_index")
            foot_px = abs((toe.x - heel.x) * w) if (heel and toe) else 0.0
            sh, hp = lms.get("shoulder"), lms.get("hip")
            torso_px = math.hypot((sh.x - hp.x) * w, (sh.y - hp.y) * h) if (sh and hp) else h * 0.25
            denom = max(foot_px, torso_px * 0.28, 25.0)
            bar_midfoot_offset_norm = round((((bar.x - midfoot.x) * w) * facing_dir) / denom, 3)

        frames_out.append(
            FrameTelemetry(
                frame_index=f_data["frame_index"],
                timestamp_sec=f_data["timestamp_sec"],
                active_side=f_data["active_side"],
                landmarks=lms,
                midfoot=midfoot,
                barbell=bar,
                torso_angle_deg=f_data["torso_angle_deg"],
                knee_angle_deg=f_data["knee_angle_deg"],
                hip_angle_deg=f_data["hip_angle_deg"],
                bar_midfoot_offset_norm=bar_midfoot_offset_norm,
                hip_below_knee_px=hip_below_knee_px,
            )
        )
    return frames_out, suitability


def segment_repetitions(
    frames: list[FrameTelemetry],
    probe: ProbeMetadata,
    suitability: VideoSuitability,
) -> list[RepMetrics]:
    """Detect squat repetitions from smoothed hip/bar vertical displacement."""
    if len(frames) < 15:
        return []

    hip_y_raw = [
        f.landmarks["hip"].y * probe.height if ("hip" in f.landmarks and f.landmarks["hip"].status != "occluded") else None
        for f in frames
    ]
    torso_px_samples = [
        math.hypot(
            (f.landmarks["shoulder"].x - f.landmarks["hip"].x) * probe.width,
            (f.landmarks["shoulder"].y - f.landmarks["hip"].y) * probe.height,
        )
        for f in frames
        if "shoulder" in f.landmarks
        and "hip" in f.landmarks
        and f.landmarks["shoulder"].status != "occluded"
        and f.landmarks["hip"].status != "occluded"
    ]
    torso_ref = float(np.median(torso_px_samples)) if torso_px_samples else probe.height * 0.25
    hip_y = _smooth_series(hip_y_raw, window=9)
    if float(np.ptp(hip_y)) < torso_ref * 0.25:
        return []

    standing_baseline = float(np.percentile(hip_y, 15))
    min_prominence = max(25.0, torso_ref * 0.28)
    min_distance = max(12, int(probe.fps * 0.9))
    peaks, _ = find_peaks(hip_y, prominence=min_prominence, distance=min_distance)

    reps: list[RepMetrics] = []
    for idx, bottom_idx in enumerate(peaks):
        bottom_y = float(hip_y[bottom_idx])
        if (bottom_y - standing_baseline) < min_prominence:
            continue

        # Walk backward to standing start, forward to lockout end
        prev_bound = int(peaks[idx - 1]) if idx > 0 else 0
        next_bound = int(peaks[idx + 1]) if idx + 1 < len(peaks) else len(frames) - 1
        thresh_y = standing_baseline + 0.14 * (bottom_y - standing_baseline)

        start_idx = int(bottom_idx)
        while start_idx > prev_bound and hip_y[start_idx] > thresh_y:
            start_idx -= 1

        end_idx = int(bottom_idx)
        while end_idx < next_bound and hip_y[end_idx] > thresh_y:
            end_idx += 1

        # Bottom pause: consecutive frames within 3% of bottom depth
        pause_band = bottom_y - 0.03 * (bottom_y - standing_baseline)
        pause_frames = int(np.sum(hip_y[max(start_idx, bottom_idx - 15) : min(end_idx, bottom_idx + 15)] >= pause_band))
        pause_sec = round(pause_frames / max(probe.fps, 1.0), 2)

        rep_frames = frames[start_idx : end_idx + 1]
        bottom_frame = frames[int(bottom_idx)]

        # Torso angle delta in first ~0.35s of ascent (positive = torso becoming more vertical early)
        ascent_probe_idx = min(end_idx, int(bottom_idx) + max(3, int(probe.fps * 0.35)))
        torso_bottom = bottom_frame.torso_angle_deg
        torso_early_ascent = frames[ascent_probe_idx].torso_angle_deg
        torso_delta = (
            round(torso_early_ascent - torso_bottom, 2)
            if (torso_bottom is not None and torso_early_ascent is not None)
            else None
        )

        # Knee forward travel relative to toe at bottom
        knee_past_toe_norm: Optional[float] = None
        kn = bottom_frame.landmarks.get("knee")
        toe = bottom_frame.landmarks.get("foot_index")
        heel = bottom_frame.landmarks.get("heel")
        if kn and toe and heel and kn.status != "occluded" and toe.status != "occluded":
            facing_dir = 1 if toe.x >= heel.x else -1
            foot_px = max(abs((toe.x - heel.x) * probe.width), torso_ref * 0.28, 25.0)
            knee_past_toe_norm = round((((kn.x - toe.x) * probe.width) * facing_dir) / foot_px, 3)

        # Head pitch relative to horizontal (positive = looking up, negative = looking down)
        head_pitch: Optional[float] = None
        ear = bottom_frame.landmarks.get("ear")
        nose = bottom_frame.landmarks.get("nose")
        if ear and nose and heel and toe and ear.status != "occluded" and nose.status != "occluded":
            facing_dir = 1 if toe.x >= heel.x else -1
            dx = (nose.x - ear.x) * probe.width * facing_dir
            dy = (ear.y - nose.y) * probe.height
            head_pitch = round(math.degrees(math.atan2(dy, max(abs(dx), 1e-3))), 1)

        bar_offsets = [f.bar_midfoot_offset_norm for f in rep_frames if f.bar_midfoot_offset_norm is not None]
        bar_drift_range = round(max(bar_offsets) - min(bar_offsets), 3) if len(bar_offsets) >= 3 else None

        pose_confs = [
            lm.visibility
            for f in rep_frames
            for k, lm in f.landmarks.items()
            if k in ("shoulder", "hip", "knee", "ankle")
        ]
        bar_confs = [f.barbell.confidence for f in rep_frames if f.barbell.status != "occluded"]

        flags: list[str] = []
        if bottom_frame.hip_below_knee_px is not None and abs(bottom_frame.hip_below_knee_px) <= torso_ref * 0.06:
            flags.append("Borderline depth within pose-vs-shorts-crease anatomical proxy tolerance.")
        if not suitability.framing_ok:
            flags.append("Framing clipped head or shoe sole in portion of clip.")
        if not suitability.camera_stationary:
            flags.append("Camera movement reduces confidence in floor-referenced bar path.")
        if suitability.side_profile_score < 0.55:
            flags.append("Oblique camera angle may distort horizontal bar offset and depth plane.")
        if len(bar_confs) < len(rep_frames) * 0.5:
            flags.append("Barbell tracking lost/occluded for >50% of this repetition.")

        hip_below_norm = (
            round(bottom_frame.hip_below_knee_px / torso_ref, 3)
            if bottom_frame.hip_below_knee_px is not None
            else None
        )

        reps.append(
            RepMetrics(
                rep_number=len(reps) + 1,
                start_frame=start_idx,
                bottom_frame=int(bottom_idx),
                end_frame=end_idx,
                start_sec=frames[start_idx].timestamp_sec,
                bottom_sec=bottom_frame.timestamp_sec,
                end_sec=frames[end_idx].timestamp_sec,
                bottom_pause_sec=pause_sec,
                hip_below_knee_px_at_bottom=bottom_frame.hip_below_knee_px,
                hip_below_knee_norm_at_bottom=hip_below_norm,
                torso_angle_bottom_deg=torso_bottom,
                torso_angle_ascent_delta_deg=torso_delta,
                knee_past_toe_norm_at_bottom=knee_past_toe_norm,
                bar_drift_range_norm=bar_drift_range,
                bar_midfoot_offset_bottom_norm=bottom_frame.bar_midfoot_offset_norm,
                head_pitch_deg=head_pitch,
                pose_confidence_avg=round(float(np.mean(pose_confs)) if pose_confs else 0.0, 2),
                bar_confidence_avg=round(float(np.mean(bar_confs)) if bar_confs else 0.0, 2),
                uncertainty_flags=flags,
            )
        )
    return reps


def extract_keyframe_snapshots(
    video_path: Path,
    reps: list[RepMetrics],
    frames: list[FrameTelemetry],
) -> list[dict]:
    """Extract compact JPEG keyframes (setup + per-rep bottom/ascent) for Gemini multimodal review."""
    target_indices: list[tuple[str, int]] = []
    if frames:
        target_indices.append(("Setup / Initial frame", 0))
    for rep in reps:
        mid_desc = (rep.start_frame + rep.bottom_frame) // 2
        early_asc = min(rep.end_frame, rep.bottom_frame + max(4, (rep.end_frame - rep.bottom_frame) // 4))
        target_indices.extend(
            [
                (f"Rep {rep.rep_number} Start (t={rep.start_sec:.2f}s)", rep.start_frame),
                (f"Rep {rep.rep_number} Mid-Descent", mid_desc),
                (f"Rep {rep.rep_number} Bottom (t={rep.bottom_sec:.2f}s)", rep.bottom_frame),
                (f"Rep {rep.rep_number} Early Ascent", early_asc),
                (f"Rep {rep.rep_number} Lockout (t={rep.end_sec:.2f}s)", rep.end_frame),
            ]
        )
    if len(frames) > 2:
        target_indices.append((f"Final frame (t={frames[-1].timestamp_sec:.2f}s)", len(frames) - 1))

    # Deduplicate and cap keyframes at 14 to stay comfortably within free-tier TPM limits
    seen = set()
    unique_targets: list[tuple[str, int]] = []
    for label, idx in target_indices:
        if idx not in seen and 0 <= idx < len(frames):
            seen.add(idx)
            unique_targets.append((label, idx))
    unique_targets = unique_targets[:14]

    cap = cv2.VideoCapture(str(video_path))
    snapshots: list[dict] = []
    for label, f_idx in unique_targets:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
        ok, frame_bgr = cap.read()
        if not ok:
            continue
        h, w = frame_bgr.shape[:2]
        scale = min(1.0, 640.0 / max(w, h))
        if scale < 1.0:
            frame_bgr = cv2.resize(frame_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        ok_enc, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if ok_enc:
            snapshots.append(
                {
                    "label": label,
                    "frame_index": f_idx,
                    "timestamp_sec": frames[f_idx].timestamp_sec,
                    "jpeg_b64": base64.b64encode(buf.tobytes()).decode("ascii"),
                }
            )
    cap.release()
    return snapshots
