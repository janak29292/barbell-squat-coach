"""Barbell plate / bar-end CV tracker anchored to the upper-back/shoulder region."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from app.models import BarbellPoint
from app.video import ProbeMetadata


def _detect_plate_circle(gray: np.ndarray, roi: tuple[int, int, int, int], min_r: int, max_r: int) -> Optional[tuple[float, float, float]]:
    """Search a shoulder-centered ROI for a circular weight plate via HoughCircles."""
    x1, y1, x2, y2 = roi
    crop = gray[y1:y2, x1:x2]
    if crop.size == 0 or crop.shape[0] < 24 or crop.shape[1] < 24:
        return None
    blurred = cv2.GaussianBlur(crop, (7, 7), 1.5)
    circles = cv2.HoughCircles(
        blurred,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=max(16, min_r),
        param1=90,
        param2=28,
        minRadius=max(8, min_r),
        maxRadius=max(14, max_r),
    )
    if circles is None or len(circles[0]) == 0:
        return None
    cx, cy, r = circles[0][0]
    return float(x1 + cx), float(y1 + cy), float(r)


def _find_best_bar_anchor(
    gray: np.ndarray,
    shoulder_px: tuple[float, float],
    torso_len_px: float,
) -> tuple[Optional[tuple[float, float]], float, str, float]:
    """Locate initial barbell plate or sleeve center near the shoulder."""
    h, w = gray.shape
    sx, sy = shoulder_px
    pad = int(max(45, torso_len_px * 0.55))
    x1, y1 = max(0, int(sx - pad)), max(0, int(sy - pad))
    x2, y2 = min(w, int(sx + pad)), min(h, int(sy + pad * 0.65))

    min_r = int(max(12, torso_len_px * 0.16))
    max_r = int(max(min_r + 12, torso_len_px * 0.52))
    circle = _detect_plate_circle(gray, (x1, y1, x2, y2), min_r=min_r, max_r=max_r)
    if circle is not None:
        cx, cy, r = circle
        return (cx, cy), 0.88, "hough_plate", r

    # Fallback: strong circular/barbell gradient centroid slightly posterior/superior to shoulder
    crop = gray[y1:y2, x1:x2]
    if crop.size == 0:
        return None, 0.0, "none", 0.0
    gx = cv2.Sobel(crop, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(crop, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    if float(np.max(mag)) < 25.0:
        return None, 0.0, "none", 0.0

    # Bias slightly toward shoulder location
    yy, xx = np.mgrid[y1:y2, x1:x2]
    dist_w = np.exp(-(((xx - sx) ** 2 + (yy - (sy - 0.08 * torso_len_px)) ** 2) / (2 * (0.28 * torso_len_px) ** 2)))
    score = mag * dist_w
    my, mx = np.unravel_index(np.argmax(score), score.shape)
    return (float(x1 + mx), float(y1 + my)), 0.58, "gradient_sleeve_est", max(14.0, torso_len_px * 0.18)


def _sample_patch_points(gray: np.ndarray, center: tuple[float, float], radius: float) -> Optional[np.ndarray]:
    h, w = gray.shape
    cx, cy = int(round(center[0])), int(round(center[1]))
    r = int(max(14, min(radius * 0.65, 55)))
    x1, y1 = max(0, cx - r), max(0, cy - r)
    x2, y2 = min(w, cx + r), min(h, cy + r)
    if x2 - x1 < 12 or y2 - y1 < 12:
        return None
    mask = np.zeros_like(gray)
    mask[y1:y2, x1:x2] = 255
    pts = cv2.goodFeaturesToTrack(gray, maxCorners=28, qualityLevel=0.04, minDistance=4, mask=mask)
    return pts


def track_barbell_path(
    video_path: Path,
    parsed_frames: list[dict],
    probe: ProbeMetadata,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
) -> list[BarbellPoint]:
    """Track barbell center across frames using ROI Hough/gradient anchor + forward-backward LK optical flow."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open video for barbell tracking: {video_path}")

    total_frames = len(parsed_frames)
    results: list[BarbellPoint] = []

    prev_gray: Optional[np.ndarray] = None
    bar_center: Optional[tuple[float, float]] = None
    bar_radius: float = 24.0
    track_pts: Optional[np.ndarray] = None
    tracked_count = 0
    lock_announced = False

    lk_params = dict(winSize=(21, 21), maxLevel=3, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03))

    for f_idx in range(total_frames):
        ok, frame_bgr = cap.read()
        if not ok:
            results.append(BarbellPoint(status="occluded", confidence=0.0, method="eof"))
            continue

        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        f_data = parsed_frames[f_idx]
        lms = f_data.get("landmarks") or {}
        shoulder = lms.get("shoulder")
        hip = lms.get("hip")

        shoulder_px: Optional[tuple[float, float]] = None
        torso_len = probe.height * 0.25
        if shoulder and shoulder.status != "occluded":
            shoulder_px = (shoulder.x * probe.width, shoulder.y * probe.height)
            if hip and hip.status != "occluded":
                torso_len = max(40.0, math.hypot((shoulder.x - hip.x) * probe.width, (shoulder.y - hip.y) * probe.height))

        point_out = BarbellPoint(status="occluded", confidence=0.0, method="untracked")

        # 1. Propagate via forward-backward optical flow if we have an active lock
        if prev_gray is not None and bar_center is not None and track_pts is not None and len(track_pts) >= 4:
            next_pts, st_fwd, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, track_pts, None, **lk_params)
            back_pts, st_bwd, _ = cv2.calcOpticalFlowPyrLK(gray, prev_gray, next_pts, None, **lk_params)
            valid = (st_fwd.ravel() == 1) & (st_bwd.ravel() == 1)
            fb_err = np.linalg.norm(track_pts.reshape(-1, 2) - back_pts.reshape(-1, 2), axis=1)
            good = valid & (fb_err < 2.2)

            if int(np.sum(good)) >= 4:
                disp = next_pts.reshape(-1, 2)[good] - track_pts.reshape(-1, 2)[good]
                dx, dy = float(np.median(disp[:, 0])), float(np.median(disp[:, 1]))
                cand_x = float(np.clip(bar_center[0] + dx, 0, probe.width - 1))
                cand_y = float(np.clip(bar_center[1] + dy, 0, probe.height - 1))

                # Sanity check against shoulder distance so tracker never sticks to rack uprights
                dist_ok = True
                if shoulder_px is not None:
                    dist_to_sh = math.hypot(cand_x - shoulder_px[0], cand_y - shoulder_px[1])
                    if dist_to_sh > torso_len * 0.65:
                        dist_ok = False

                if dist_ok:
                    bar_center = (cand_x, cand_y)
                    # Periodic circle re-snap when tracking a plate
                    if f_idx % 8 == 0:
                        r_pad = int(max(28, bar_radius * 1.35))
                        snap_roi = (
                            max(0, int(cand_x - r_pad)),
                            max(0, int(cand_y - r_pad)),
                            min(probe.width, int(cand_x + r_pad)),
                            min(probe.height, int(cand_y + r_pad)),
                        )
                        snapped = _detect_plate_circle(
                            gray, snap_roi, min_r=int(max(10, bar_radius * 0.7)), max_r=int(bar_radius * 1.3)
                        )
                        if snapped is not None:
                            bar_center = (0.6 * snapped[0] + 0.4 * cand_x, 0.6 * snapped[1] + 0.4 * cand_y)
                            bar_radius = 0.7 * bar_radius + 0.3 * snapped[2]

                    conf = round(float(np.clip(np.sum(good) / max(len(track_pts), 8), 0.45, 0.96)), 2)
                    status = "observed" if conf >= 0.65 else "estimated"
                    point_out = BarbellPoint(
                        x=round(bar_center[0] / probe.width, 5),
                        y=round(bar_center[1] / probe.height, 5),
                        confidence=conf,
                        status=status,
                        method="optical_flow",
                    )
                    track_pts = _sample_patch_points(gray, bar_center, bar_radius)
                else:
                    bar_center = None
                    track_pts = None
            else:
                bar_center = None
                track_pts = None

        # 2. Initialize or re-acquire around shoulder if untracked
        if bar_center is None and shoulder_px is not None:
            anchor, conf, method, rad = _find_best_bar_anchor(gray, shoulder_px, torso_len)
            if anchor is not None and conf >= 0.5:
                bar_center = anchor
                bar_radius = rad
                track_pts = _sample_patch_points(gray, bar_center, bar_radius)
                status = "observed" if conf >= 0.65 else "estimated"
                point_out = BarbellPoint(
                    x=round(bar_center[0] / probe.width, 5),
                    y=round(bar_center[1] / probe.height, 5),
                    confidence=round(conf, 2),
                    status=status,
                    method=method,
                )
                if on_progress and not lock_announced:
                    lock_announced = True
                    on_progress(f_idx + 1, total_frames, f"Barbell locked via {method} (confidence {conf:.2f}).")

        if point_out.status != "occluded":
            tracked_count += 1
        results.append(point_out)
        prev_gray = gray

        if on_progress and f_idx % 20 == 0:
            on_progress(f_idx + 1, total_frames, f"Tracking barbell path: {f_idx + 1} / {total_frames} frames")

    cap.release()
    if on_progress:
        ratio = tracked_count / max(total_frames, 1)
        on_progress(total_frames, total_frames, f"Barbell tracked in {tracked_count}/{total_frames} frames ({ratio:.0%}).")
    return results
