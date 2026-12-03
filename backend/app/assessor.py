"""Skill-driven multimodal Gemini assessment agent with live thinking streaming."""

from __future__ import annotations

import base64
import json
from typing import Callable, Optional

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import Settings
from app.models import AssessmentReport, FrameTelemetry, RepMetrics, VideoSuitability
from app.skill_loader import LoadedSkill


def _build_prompt_payload(
    skill: LoadedSkill,
    suitability: VideoSuitability,
    reps: list[RepMetrics],
    frames: list[FrameTelemetry],
) -> str:
    """Assemble grounded telemetry summary + skill instructions for Gemini."""
    telemetry_summary = {
        "video_suitability": suitability.model_dump(),
        "repetitions_detected": len(reps),
        "repetitions": [r.model_dump() for r in reps],
        "notes_on_coordinates": {
            "hip_below_knee_px_at_bottom": "Positive means hip joint landmark is lower on screen (deeper) than knee joint landmark. Remember PoseLandmarker hip = greater trochanter, whereas Figure 2-1 uses shorts crease vs. top of patella.",
            "torso_angle_bottom_deg": "Torso plane vs. horizontal floor (0=horizontal, 90=vertical).",
            "torso_angle_ascent_delta_deg": "Change over first ~0.35s of ascent; positive means torso becomes more vertical immediately (chest rising ahead of hips).",
            "bar_midfoot_offset_norm": "Horizontal bar minus midfoot divided by foot length; + is forward toward toes, - is behind midfoot.",
            "knee_past_toe_norm_at_bottom": "Horizontal knee minus toe divided by foot length; + is knee forward of toes.",
            "head_pitch_deg": "Ear-to-nose pitch vs. horizontal; negative = chin/gaze angled down, positive = angled up.",
        },
        "total_frames": len(frames),
    }

    return (
        "You are an embedded barbell squat biomechanics coach agent.\n"
        "You MUST evaluate the video strictly using the externalized SKILL document below and the provided CV telemetry + keyframe images.\n"
        "Do NOT invent numeric pass/fail cutoffs and claim they come from the reference document.\n"
        "If repetitions_detected == 0, or if a criterion cannot be reliably verified from the side view / keyframe / telemetry, "
        "you MUST set result='cannot_assess' and explain the exact limitation.\n"
        "Every finding MUST cite exact Reference Page numbers (Ref pp. 1-35) and Figure numbers from the SKILL document.\n\n"
        f"=== ACTIVE SKILL (hash: {skill.sha256_short}) ===\n"
        f"{skill.content}\n\n"
        "=== DETERMINISTIC CV TELEMETRY ===\n"
        f"{json.dumps(telemetry_summary, indent=2)}\n\n"
        "Return valid JSON matching the AssessmentReport schema. "
        "Include findings for every detected repetition (criteria A1-A5, B1-B2) plus set_level findings for B3 and Group C disclosures."
    )


def run_gemini_assessment(
    settings: Settings,
    skill: LoadedSkill,
    suitability: VideoSuitability,
    reps: list[RepMetrics],
    frames: list[FrameTelemetry],
    keyframes: list[dict],
    model_name: Optional[str] = None,
    on_thinking: Optional[Callable[[str], None]] = None,
    on_step: Optional[Callable[[str], None]] = None,
) -> tuple[AssessmentReport, str]:
    """Stream Gemini thinking & structured assessment grounded in SKILL.md."""
    preferred_model = model_name or settings.gemini_model
    if not settings.gemini_api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not configured. Create a free API key at Google AI Studio "
            "(https://aistudio.google.com/) and export GEMINI_API_KEY in your environment or .env file."
        )

    if on_step:
        on_step(f"Loaded SKILL.md (version {skill.sha256_short}) · Preparing {len(keyframes)} keyframes & {len(reps)} rep(s)...")

    prompt_text = _build_prompt_payload(skill, suitability, reps, frames)
    contents: list = [prompt_text]
    for snap in keyframes:
        contents.append(f"Keyframe [{snap['label']}] (frame #{snap['frame_index']}, t={snap['timestamp_sec']:.2f}s):")
        contents.append(
            types.Part.from_bytes(
                data=base64.b64decode(snap["jpeg_b64"]),
                mime_type="image/jpeg",
            )
        )

    client = genai.Client(api_key=settings.gemini_api_key)

    def _call_model(target_model: str, thinking_effort: Optional[str], stream: bool) -> str:
        config_kwargs: dict = {
            "response_mime_type": "application/json",
            "response_schema": AssessmentReport,
            "temperature": 0.2,
        }
        if thinking_effort is not None:
            if "gemini-2.5" in target_model:
                config_kwargs["thinking_config"] = types.ThinkingConfig(
                    include_thoughts=True,
                    thinking_budget=1024,
                )
            else:
                level = getattr(types.ThinkingLevel, thinking_effort, types.ThinkingLevel.LOW)
                config_kwargs["thinking_config"] = types.ThinkingConfig(
                    include_thoughts=True,
                    thinking_level=level,
                )
        config = types.GenerateContentConfig(**config_kwargs)

        if on_step:
            mode_label = (
                f"thinking={thinking_effort} ({'stream' if stream else 'direct'})"
                if thinking_effort
                else "fast direct JSON mode"
            )
            on_step(f"Calling Gemini ({target_model}) · {mode_label}...")

        if not stream:
            resp = client.models.generate_content(model=target_model, contents=contents, config=config)
            if resp.candidates and resp.candidates[0].content and resp.candidates[0].content.parts:
                texts = []
                for part in resp.candidates[0].content.parts:
                    if getattr(part, "thought", False):
                        if part.text and on_thinking:
                            on_thinking(part.text)
                    elif part.text:
                        texts.append(part.text)
                return "".join(texts).strip()
            return (resp.text or "").strip()

        json_chunks: list[str] = []
        response_stream = client.models.generate_content_stream(
            model=target_model,
            contents=contents,
            config=config,
        )
        for chunk in response_stream:
            if not chunk.candidates:
                continue
            content = chunk.candidates[0].content
            if not content or not content.parts:
                continue
            for part in content.parts:
                if getattr(part, "thought", False):
                    if part.text and on_thinking:
                        on_thinking(part.text)
                elif part.text:
                    json_chunks.append(part.text)
        return "".join(json_chunks).strip()

    used_model = preferred_model
    try:
        raw_json = _call_model(preferred_model, thinking_effort="MEDIUM", stream=True)
    except genai_errors.APIError as exc:
        msg = str(exc)
        if exc.code == 429 or "RESOURCE_EXHAUSTED" in msg:
            raise RuntimeError(
                f"Gemini Free Tier rate limit reached (429) on {preferred_model}. Wait 30-60s and try again."
            ) from exc
        if exc.code == 400 and "thinking" in msg.lower():
            if on_thinking:
                on_thinking(f"[{preferred_model}] Native thinking unsupported; using standard structured mode...\n")
            raw_json = _call_model(preferred_model, thinking_effort=None, stream=True)
        else:
            raise RuntimeError(f"Gemini API error ({exc.code}) on {preferred_model}: {msg}") from exc

    if on_step:
        on_step(f"Validating {used_model} output against structured finding & citation schema...")

    if not raw_json:
        raise RuntimeError("Gemini returned an empty assessment response.")

    report = AssessmentReport.model_validate_json(raw_json)
    if on_step:
        on_step(f"Validated {len(report.findings)} grounded finding(s) via {used_model} (SKILL {skill.sha256_short}).")
    return report, used_model
