"""FFmpeg / FFprobe video validation, rotation baking, and deterministic normalization."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


@dataclass
class ProbeMetadata:
    width: int
    height: int
    duration_sec: float
    fps: float
    rotation: int
    codec: str


def _parse_fps(rate_str: str) -> float:
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        num, den = float(num_s), float(den_s)
        return round(num / den, 3) if den else 30.0
    return float(rate_str) if rate_str else 30.0


def probe_video(input_path: Path) -> ProbeMetadata:
    """Inspect video stream metadata using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(input_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise ValueError("Unable to read video container with ffprobe. Ensure the file is a valid MP4, MOV, or WebM.")

    info = json.loads(proc.stdout or "{}")
    streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    if not streams:
        raise ValueError("No video stream found in uploaded file.")

    vstream = streams[0]
    width = int(vstream.get("width", 0))
    height = int(vstream.get("height", 0))
    if width <= 0 or height <= 0:
        raise ValueError("Video stream has invalid dimensions.")

    duration = float(vstream.get("duration") or info.get("format", {}).get("duration") or 0.0)
    fps = _parse_fps(vstream.get("avg_frame_rate") or vstream.get("r_frame_rate") or "30/1")

    rotation = 0
    tags = vstream.get("tags") or {}
    if "rotate" in tags:
        try:
            rotation = int(tags["rotate"])
        except ValueError:
            rotation = 0
    for side in vstream.get("side_data_list", []):
        if "rotation" in side:
            try:
                rotation = int(side["rotation"])
            except (TypeError, ValueError):
                pass

    return ProbeMetadata(
        width=width,
        height=height,
        duration_sec=round(duration, 2),
        fps=fps,
        rotation=rotation,
        codec=str(vstream.get("codec_name", "unknown")),
    )


def normalize_video(
    input_path: Path,
    output_path: Path,
    target_fps: int = 30,
    max_duration_sec: float = 60.0,
    on_status: Optional[Callable[[str], None]] = None,
) -> ProbeMetadata:
    """Validate duration and normalize video to upright, CFR H.264 MP4 for exact CV/UI sync."""
    meta = probe_video(input_path)
    if meta.duration_sec <= 0.4:
        raise ValueError("Video is too short (< 0.4s) to analyze a squat repetition.")
    if meta.duration_sec > max_duration_sec:
        raise ValueError(
            f"Video duration ({meta.duration_sec:.1f}s) exceeds the {max_duration_sec:.0f}s limit. "
            "Please trim the clip to a single set."
        )

    if on_status:
        rot_note = f" · baking {meta.rotation}° rotation" if meta.rotation else ""
        on_status(
            f"Probed {meta.width}×{meta.height} ({meta.codec}) @ {meta.fps:.1f}fps, "
            f"{meta.duration_sec:.1f}s{rot_note}. Normalizing to {target_fps}fps..."
        )

    # FFmpeg auto-applies displaymatrix rotation; cap max dim <= 960 and threads <= 2 for 512 MB hosts
    vf = f"fps={target_fps},scale='if(gt(iw,ih),min(960,iw),-2)':'if(gt(iw,ih),-2,min(960,ih))'"
    cmd = [
        "ffmpeg",
        "-y",
        "-threads",
        "2",
        "-i",
        str(input_path),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-threads",
        "2",
        "-pix_fmt",
        "yuv420p",
        "-an",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not output_path.exists():
        raise RuntimeError(f"FFmpeg normalization failed: {proc.stderr[-400:]}")

    norm_meta = probe_video(output_path)
    norm_meta.rotation = meta.rotation
    if on_status:
        on_status(
            f"Normalized stream ready: {norm_meta.width}×{norm_meta.height} @ {norm_meta.fps:.0f}fps "
            f"({norm_meta.duration_sec:.1f}s)."
        )
    return norm_meta
