"""Pydantic data models for CV telemetry, job state, and skill-grounded assessments."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

PointStatus = Literal["observed", "estimated", "occluded"]
FindingResult = Literal["meets_standard", "does_not_meet_standard", "cannot_assess"]
FindingScope = Literal["rep", "set_level"]


class LandmarkPoint(BaseModel):
    x: float
    y: float
    visibility: float
    status: PointStatus


class BarbellPoint(BaseModel):
    x: Optional[float] = None
    y: Optional[float] = None
    confidence: float = 0.0
    status: PointStatus = "occluded"
    method: str = "none"


class FrameTelemetry(BaseModel):
    frame_index: int
    timestamp_sec: float
    active_side: Literal["left", "right"]
    landmarks: dict[str, LandmarkPoint]
    midfoot: Optional[LandmarkPoint] = None
    barbell: BarbellPoint
    torso_angle_deg: Optional[float] = None
    knee_angle_deg: Optional[float] = None
    hip_angle_deg: Optional[float] = None
    bar_midfoot_offset_norm: Optional[float] = None
    hip_below_knee_px: Optional[float] = None


class RepMetrics(BaseModel):
    rep_number: int
    start_frame: int
    bottom_frame: int
    end_frame: int
    start_sec: float
    bottom_sec: float
    end_sec: float
    bottom_pause_sec: float
    hip_below_knee_px_at_bottom: Optional[float] = None
    hip_below_knee_norm_at_bottom: Optional[float] = None
    torso_angle_bottom_deg: Optional[float] = None
    torso_angle_ascent_delta_deg: Optional[float] = None
    knee_past_toe_norm_at_bottom: Optional[float] = None
    bar_drift_range_norm: Optional[float] = None
    bar_midfoot_offset_bottom_norm: Optional[float] = None
    head_pitch_deg: Optional[float] = None
    pose_confidence_avg: float = 0.0
    bar_confidence_avg: float = 0.0
    uncertainty_flags: list[str] = Field(default_factory=list)


class VideoSuitability(BaseModel):
    width: int
    height: int
    fps: float
    duration_sec: float
    total_frames: int
    rotation_applied: int = 0
    active_side: Literal["left", "right"] = "left"
    framing_ok: bool = True
    camera_stationary: bool = True
    camera_drift_norm: float = 0.0
    side_profile_score: float = 1.0
    occlusion_ratio: float = 0.0
    barbell_tracking_ratio: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class SquatFinding(BaseModel):
    repetition: int = Field(description="1-indexed repetition number, or 0 for set_level findings.")
    scope: FindingScope
    criterion: str
    source_section: str
    result: FindingResult
    timestamp_sec: Optional[float] = None
    frame_index: Optional[int] = None
    observed_measurement: str
    explanation: str
    actionable_feedback: str
    uncertainty: str


class AssessmentReport(BaseModel):
    overall_summary: str
    video_suitability_summary: str
    top_priorities: list[str] = Field(default_factory=list)
    unassessable_notes: list[str] = Field(default_factory=list)
    findings: list[SquatFinding] = Field(default_factory=list)


class AnalysisResult(BaseModel):
    job_id: str
    suitability: VideoSuitability
    reps: list[RepMetrics]
    frames: list[FrameTelemetry]
    assessment: AssessmentReport
    skill_version_hash: str
    model_used: str = ""
