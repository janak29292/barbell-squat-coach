# AI Usage Account

## What Was Delegated to AI
- Initial extraction and page-by-page mapping of the 35-page reference PDF (`Ref pp. 1–35`) into `backend/skills/squat-assessment/SKILL.md` with Group A/B/C side-view observability rules.
- Scaffolding and implementation of the FastAPI backend (FFmpeg normalization, MediaPipe `PoseLandmarker`, OpenCV barbell tracker, HMAC session security, SSE event bus, Gemini streaming assessor) and ReactJS + Canvas overlay frontend.

## What Was Inspected & Verified
- Verified every citation in `SKILL.md` against the actual PDF pages and figures (e.g., confirming Ref pp. 1–35 map to combined PDF pp. 4–38, Figure 2-1 depth landmarks A/B, Figure 2-5 diagnostic angles, Figure 2-12 foot placement, Figure 2-15/2-16 eye gaze, and Ref p. 35 error summary).
- Checked runtime environment tooling (`Python 3.12.7`, `Node v25.2.1`, `FFmpeg 2024-10-02`) and extracted the exact Common Sample URL (`https://youtube.com/shorts/TRvg083BrXY?si=qXAnreEaVGVgQ_LQ`) directly from the assignment PDF binary.
- Verified current 2026 free-tier hosting RAM limits and SDK APIs before locking architectural choices.

## Meaningful Mistakes / Pitfalls Caught and Corrected
1. **Render Free Tier 512 MB RAM OOM Trap:** Initial free-hosting comparison considered Render Free Web Services alongside Hugging Face Spaces. Checking current 2026 memory limits showed Render Free caps at **512 MB RAM**, which risks Out-Of-Memory crashes when loading Python + MediaPipe + OpenCV + FFmpeg buffers. Pivoted to **Hugging Face Spaces Docker (CPU Basic: 16 GB RAM, 2 vCPU)** with a writable non-root UID 1000 `/app/backend/tmp` directory.
2. **Legacy `mp.solutions.pose` vs. `PoseLandmarker` Tasks API:** Caught that `mp.solutions.pose` is legacy/frozen and prone to Python 3.12/NumPy compatibility issues; implemented `mediapipe.tasks.vision.PoseLandmarker` with `RunningMode.VIDEO` and explicit monotonic timestamps instead.
3. **HF Spaces Iframe Cookie & SSE Proxy Buffering:** Browser `EventSource` cannot send custom `X-App-Session` headers and Hugging Face's embedded iframe can block `SameSite=Lax` cookies; fixed by supporting session-signed `?token=` on SSE, `fetch` + `URL.createObjectURL` for authenticated `<video>` loading, and `X-Accel-Buffering: no` so live LLM thinking streams without proxy stalls.
4. **Facing-Direction Sign Normalization:** Caught that horizontal bar-to-midfoot and knee-to-toe pixel offsets invert depending on whether the lifter faces left or right in frame; normalized horizontal signs using `facing_dir` (`toe.x >= heel.x`) so `+` consistently means forward toward the toes.
