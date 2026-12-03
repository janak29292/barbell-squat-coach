"""Skill-driven multimodal Gemini assessment agent with live thinking streaming."""

from __future__ import annotations

import base64
import json
import time
from typing import Callable, Optional

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import SUPPORTED_GEMINI_MODELS, Settings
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

    def _stream_call(target_model: str, use_thinking: bool) -> str:
        config_kwargs: dict = {
            "response_mime_type": "application/json",
            "response_schema": AssessmentReport,
            "temperature": 0.2,
        }
        if use_thinking:
            if "gemini-2.5" in target_model:
                config_kwargs["thinking_config"] = types.ThinkingConfig(
                    include_thoughts=True,
                    thinking_budget=2048,
                )
            else:
                config_kwargs["thinking_config"] = types.ThinkingConfig(
                    include_thoughts=True,
                    thinking_level=types.ThinkingLevel.MEDIUM,
                )
        config = types.GenerateContentConfig(**config_kwargs)

        if on_step:
            mode_label = "with live thinking stream" if use_thinking else "standard structured mode"
            on_step(f"Calling Gemini ({target_model}) {mode_label}...")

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

    candidates = [preferred_model] + [
        m["id"] for m in SUPPORTED_GEMINI_MODELS if m["id"] != preferred_model
    ]

    raw_json = ""
    used_model = preferred_model
    last_error: Optional[Exception] = None

    for idx, cand_model in enumerate(candidates):
        for attempt in range(2):
            try:
                raw_json = _stream_call(cand_model, use_thinking=True)
                used_model = cand_model
                last_error = None
                break
            except genai_errors.APIError as exc:
                msg = str(exc)
                last_error = exc
                if exc.code == 400 and "thinking" in msg.lower():
                    if on_thinking:
                        on_thinking(f"[{cand_model}] Native thinking unsupported; retrying standard structured mode...\n")
                    try:
                        raw_json = _stream_call(cand_model, use_thinking=False)
                        used_model = cand_model
                        last_error = None
                        break
                    except genai_errors.APIError as inner_exc:
                        last_error = inner_exc
                        exc = inner_exc
                        msg = str(inner_exc)

                is_transient = exc.code in (429, 500, 503, 504) or any(
                    k in msg for k in ("UNAVAILABLE", "RESOURCE_EXHAUSTED", "overloaded", "high demand")
                )
                if is_transient and attempt == 0:
                    if on_step:
                        on_step(f"{cand_model} returned {exc.code} (temporary demand/quota); retrying in 2s...")
                    time.sleep(2.0)
                    continue
                if is_transient and idx + 1 < len(candidates):
                    next_model = candidates[idx + 1]
                    if on_step:
                        on_step(f"{cand_model} unavailable ({exc.code}); falling back to {next_model}...")
                    if on_thinking:
                        on_thinking(f"\n[{cand_model} returned {exc.code}; switching to {next_model}]\n")
                    break
                if exc.code == 429 or "RESOURCE_EXHAUSTED" in msg:
                    raise RuntimeError(
                        "Gemini Free Tier rate limit reached (429) across available models. Wait 30-60s and retry."
                    ) from exc
                raise RuntimeError(f"Gemini API error ({exc.code}) on {cand_model}: {msg}") from exc
        if last_error is None and raw_json:
            break

    if last_error is not None and not raw_json:
        raise RuntimeError(f"All free-tier Gemini models returned temporary errors. Last error: {last_error}") from last_error

    if on_step:
        on_step(f"Validating {used_model} output against structured finding & citation schema...")

    if not raw_json:
        raise RuntimeError("Gemini returned an empty assessment response.")

    report = AssessmentReport.model_validate_json(raw_json)
    if on_step:
        on_step(f"Validated {len(report.findings)} grounded finding(s) via {used_model} (SKILL {skill.sha256_short}).")
    return report, used_model
