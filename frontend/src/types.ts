export type PointStatus = "observed" | "estimated" | "occluded";
export type FindingResult = "meets_standard" | "does_not_meet_standard" | "cannot_assess";

export interface LandmarkPoint {
  x: number;
  y: number;
  visibility: number;
  status: PointStatus;
}

export interface BarbellPoint {
  x: number | null;
  y: number | null;
  confidence: number;
  status: PointStatus;
  method: string;
}

export interface FrameTelemetry {
  frame_index: number;
  timestamp_sec: number;
  active_side: "left" | "right";
  landmarks: Record<string, LandmarkPoint>;
  midfoot: LandmarkPoint | null;
  barbell: BarbellPoint;
  torso_angle_deg: number | null;
  knee_angle_deg: number | null;
  hip_angle_deg: number | null;
  bar_midfoot_offset_norm: number | null;
  hip_below_knee_px: number | null;
}

export interface RepMetrics {
  rep_number: number;
  start_frame: number;
  bottom_frame: number;
  end_frame: number;
  start_sec: number;
  bottom_sec: number;
  end_sec: number;
  bottom_pause_sec: number;
  hip_below_knee_px_at_bottom: number | null;
  hip_below_knee_norm_at_bottom: number | null;
  torso_angle_bottom_deg: number | null;
  torso_angle_ascent_delta_deg: number | null;
  knee_past_toe_norm_at_bottom: number | null;
  bar_drift_range_norm: number | null;
  bar_midfoot_offset_bottom_norm: number | null;
  head_pitch_deg: number | null;
  pose_confidence_avg: number;
  bar_confidence_avg: number;
  uncertainty_flags: string[];
}

export interface VideoSuitability {
  width: number;
  height: number;
  fps: number;
  duration_sec: number;
  total_frames: number;
  rotation_applied: number;
  active_side: "left" | "right";
  framing_ok: boolean;
  camera_stationary: boolean;
  camera_drift_norm: number;
  side_profile_score: number;
  occlusion_ratio: number;
  barbell_tracking_ratio: number;
  warnings: string[];
}

export interface SquatFinding {
  repetition: number;
  scope: "rep" | "set_level";
  criterion: string;
  source_section: string;
  result: FindingResult;
  timestamp_sec: number | null;
  frame_index: number | null;
  observed_measurement: string;
  explanation: string;
  actionable_feedback: string;
  uncertainty: string;
}

export interface AssessmentReport {
  overall_summary: string;
  video_suitability_summary: string;
  top_priorities: string[];
  unassessable_notes: string[];
  findings: SquatFinding[];
}

export interface ModelOption {
  id: string;
  label: string;
}

export interface AnalysisResult {
  job_id: string;
  suitability: VideoSuitability;
  reps: RepMetrics[];
  frames: FrameTelemetry[];
  assessment: AssessmentReport;
  skill_version_hash: string;
  model_used?: string;
}

export interface HealthStatus {
  status: string;
  gemini_configured: boolean;
  gemini_model: string;
  supported_models?: ModelOption[];
  pose_model_ready: boolean;
  pose_model_note: string;
}

export interface SkillDoc {
  sha256_short: string;
  path: string;
  content: string;
}

export interface JobEvent {
  id: number;
  type: "stage" | "progress" | "warning" | "step" | "thinking" | "complete" | "error";
  stage: string;
  message: string;
  ts: number;
  progress_pct?: number;
  data?: Record<string, unknown>;
}
