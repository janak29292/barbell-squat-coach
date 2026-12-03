# Build Note — Barbell Squat Side-View Coach

## Architecture & Component Choices

1. **Single-Origin ReactJS (Vite + TS) + Python 3.12 FastAPI:**
   - Python provides mature, reliable video normalization (`FFmpeg`), pose estimation (`mediapipe.tasks.vision.PoseLandmarker`), and optical-flow/circle barbell tracking (`OpenCV`), while serving the compiled ReactJS UI from the same origin in Docker/HF Spaces.
   - Synchronized `<video>` + `<canvas>` overlays were chosen over server-side burned MP4 rendering for sub-second interactivity, crisp resolution-independent lines, toggleable layers, and instant timestamp seeking from findings.
2. **Externalized Document-Derived Skill (`backend/skills/squat-assessment/SKILL.md`):**
   - Extracted from *The Squat* reference pages 1–35 (combined assignment PDF pp. 4–38), classifying every criterion into side-view assessable (Group A), partially/conditionally assessable (Group B), and out-of-plane/unassessable (Group C).
   - Loaded dynamically from disk on every run with a short SHA-256 version stamp so rule changes take effect immediately without touching code.
3. **Hybrid CV + Multimodal Gemini Assessment:**
   - Pure LLMs hallucinate pixel coordinates and angles; pure CV misses visual context like plate occlusion, bar placement on traps vs. scapular spine, and eye gaze.
   - Sending deterministic per-rep telemetry **plus** up to 14 keyframe JPEGs grounded by `SKILL.md` gives verifiable, timestamped findings with live thinking tokens streamed over SSE (`ThinkingConfig(include_thoughts=True)`).
4. **Security & Abuse Prevention:**
   - Strict `ALLOWED_ORIGINS` CORS allowlist, server-side secret isolation, HMAC-signed ephemeral session tokens (`X-App-Session` + `HttpOnly` cookie), `Origin`/`Referer` verification on writes, sliding-window rate limiting, magic-byte container validation, and session-bound UUIDv4 job isolation.

## Approximate Build & Per-Video Costs

- **Infrastructure Cost:** **$0** — runs locally or on Hugging Face Spaces Docker CPU Basic (16 GB RAM, 2 vCPU, free tier without credit card; sleeps after 48h inactivity).
- **LLM API Cost:** **$0** on Google AI Studio Gemini Free Tier (`gemini-3.5-flash-lite` default for reliable free-tier availability, with UI dropdown for `gemini-4-hydrogen` and `gemini-3.8-flash`), subject to per-project RPM/TPM/RPD rate limits. *(At standard paid Flash rates, ~12–14 compressed 640px keyframes + telemetry + `SKILL.md` + structured JSON output is roughly ~8k–12k input tokens and ~1.5k–2.5k output/thinking tokens per video—well under $0.01/video.)*

## Key Trade-offs & Known Limitations

1. **2D Side-View Geometry Only:** Cannot verify stance width, ~30° toe-out angle, or lateral knee tracking (valgus); these are explicitly reported as `cannot_assess`.
2. **Landmark Proxy Gap:** MediaPipe's `hip` landmark tracks the greater trochanter, whereas Figure 2-1 defines depth using the apex of the shorts crease relative to the top of the patella. Borderline depths include an explicit uncertainty note and multimodal bottom-frame inspection.
3. **Barbell Tracking Under Occlusion:** Circular plate detection + forward-backward Lucas-Kanade optical flow works cleanly on visible plates, but an empty bar, dark/low-contrast gym background, or safety-rack occlusion can drop tracking confidence; the tracker breaks the path and flags `occluded` rather than interpolating fake bar lines.
4. **Gemini Free-Tier Privacy Trade-off:** Prompts and keyframe JPEGs sent on the Google AI Studio free tier may be used by Google for product improvement; moving to a paid tier removes training retention.
5. **Ephemeral Job Storage:** Jobs live in memory and `backend/tmp/jobs/` with TTL cleanup rather than a persistent database, fitting a stateless 4–6h prototype.

## Actual Time & Verification Status

- **Implementation & Packaging Status:** Core backend, security middleware, CV pipeline, Gemini streaming assessor, ReactJS UI, Dockerfile, and unit tests are implemented; **end-to-end live testing with a `GEMINI_API_KEY` on the common sample (`https://youtube.com/shorts/TRvg083BrXY`) and a difficult/unsuitable clip remains to be executed once dependencies and API key are configured.**
