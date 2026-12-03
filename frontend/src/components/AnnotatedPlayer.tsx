import React, { useEffect, useRef, useState } from "react";
import type { FrameTelemetry, LandmarkPoint, RepMetrics, VideoSuitability } from "../types";

interface AnnotatedPlayerProps {
  videoUrl: string;
  suitability: VideoSuitability;
  frames: FrameTelemetry[];
  reps: RepMetrics[];
  seekRequest: { timeSec: number; nonce: number } | null;
}

const BONE_PAIRS: Array<[string, string]> = [
  ["ear", "shoulder"],
  ["shoulder", "hip"],
  ["hip", "knee"],
  ["knee", "ankle"],
  ["ankle", "heel"],
  ["heel", "foot_index"],
];

function drawMarker(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  status: LandmarkPoint["status"],
  color: string,
  radius = 5,
) {
  if (status === "occluded") return;
  ctx.save();
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  if (status === "observed") {
    ctx.fillStyle = color;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = "#08101c";
    ctx.stroke();
  } else {
    ctx.setLineDash([3, 2]);
    ctx.lineWidth = 2;
    ctx.strokeStyle = color;
    ctx.stroke();
  }
  ctx.restore();
}

export const AnnotatedPlayer: React.FC<AnnotatedPlayerProps> = ({
  videoUrl,
  suitability,
  frames,
  reps,
  seekRequest,
}) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const [showSkeleton, setShowSkeleton] = useState(true);
  const [showBarPath, setShowBarPath] = useState(true);
  const [showMidfoot, setShowMidfoot] = useState(true);
  const [showDepthGuide, setShowDepthGuide] = useState(true);
  const [activeFrameIdx, setActiveFrameIdx] = useState(0);

  useEffect(() => {
    if (!seekRequest || !videoRef.current) return;
    videoRef.current.currentTime = Math.max(0, seekRequest.timeSec);
    videoRef.current.pause();
  }, [seekRequest]);

  useEffect(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || frames.length === 0) return;

    let rafId = 0;
    let vfcId = 0;
    let cancelled = false;

    const findFrameIndex = (t: number): number => {
      const est = Math.round(t * suitability.fps);
      return Math.max(0, Math.min(frames.length - 1, est));
    };

    const renderOverlay = () => {
      if (cancelled) return;
      const rect = video.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      const targetW = Math.max(1, Math.round(rect.width * dpr));
      const targetH = Math.max(1, Math.round(rect.height * dpr));
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const w = rect.width;
      const h = rect.height;
      ctx.clearRect(0, 0, w, h);

      const fIdx = findFrameIndex(video.currentTime);
      setActiveFrameIdx(fIdx);
      const f = frames[fIdx];
      if (!f) return;

      // 1. Midfoot vertical plumb line
      if (showMidfoot && f.midfoot && f.midfoot.status !== "occluded") {
        const mx = f.midfoot.x * w;
        const my = f.midfoot.y * h;
        ctx.save();
        ctx.setLineDash([6, 5]);
        ctx.strokeStyle = "rgba(56, 189, 248, 0.75)";
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.moveTo(mx, 14);
        ctx.lineTo(mx, my);
        ctx.stroke();
        ctx.restore();
        drawMarker(ctx, mx, my, f.midfoot.status, "#38bdf8", 5);
      }

      // 2. Hip-to-patella depth horizontal guide
      if (showDepthGuide && f.landmarks.knee && f.landmarks.knee.status !== "occluded") {
        const ky = f.landmarks.knee.y * h;
        ctx.save();
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle =
          f.hip_below_knee_px !== null && f.hip_below_knee_px > 0
            ? "rgba(34, 197, 94, 0.78)"
            : "rgba(245, 158, 11, 0.72)";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(Math.max(0, f.landmarks.knee.x * w - 95), ky);
        ctx.lineTo(Math.min(w, f.landmarks.knee.x * w + 95), ky);
        ctx.stroke();
        ctx.restore();
      }

      // 3. Skeleton & observed vs. estimated landmarks
      if (showSkeleton) {
        for (const [aKey, bKey] of BONE_PAIRS) {
          const a = f.landmarks[aKey];
          const b = f.landmarks[bKey];
          if (!a || !b || a.status === "occluded" || b.status === "occluded") continue;
          ctx.save();
          ctx.lineWidth = 2.5;
          if (a.status === "estimated" || b.status === "estimated") {
            ctx.setLineDash([5, 4]);
            ctx.strokeStyle = "rgba(250, 204, 21, 0.85)";
          } else {
            ctx.strokeStyle = "rgba(34, 197, 94, 0.9)";
          }
          ctx.beginPath();
          ctx.moveTo(a.x * w, a.y * h);
          ctx.lineTo(b.x * w, b.y * h);
          ctx.stroke();
          ctx.restore();
        }

        for (const [key, pt] of Object.entries(f.landmarks)) {
          if (key === "nose") continue;
          const color = pt.status === "observed" ? "#22c55e" : "#facc15";
          drawMarker(ctx, pt.x * w, pt.y * h, pt.status, color, 4.5);
        }
      }

      // 4. Barbell path polyline (only across tracked frames, broken on occlusion)
      if (showBarPath) {
        ctx.save();
        ctx.lineWidth = 2.4;
        ctx.strokeStyle = "#f43f5e";
        ctx.beginPath();
        let penDown = false;
        const startTrace = Math.max(0, fIdx - 180);
        for (let i = startTrace; i <= fIdx; i++) {
          const bp = frames[i].barbell;
          if (bp.status === "occluded" || bp.x === null || bp.y === null) {
            penDown = false;
            continue;
          }
          const bx = bp.x * w;
          const by = bp.y * h;
          if (!penDown) {
            ctx.moveTo(bx, by);
            penDown = true;
          } else {
            ctx.lineTo(bx, by);
          }
        }
        ctx.stroke();
        ctx.restore();

        if (f.barbell.status !== "occluded" && f.barbell.x !== null && f.barbell.y !== null) {
          drawMarker(ctx, f.barbell.x * w, f.barbell.y * h, f.barbell.status, "#f43f5e", 7);
        }
      }

      // 5. Compact HUD readout
      ctx.save();
      ctx.fillStyle = "rgba(8, 12, 20, 0.76)";
      ctx.fillRect(10, 10, 232, 58);
      ctx.fillStyle = "#e2e8f0";
      ctx.font = "12px ui-monospace, SFMono-Regular, Menlo, monospace";
      const torsoTxt = f.torso_angle_deg !== null ? `${f.torso_angle_deg.toFixed(0)}°` : "N/A";
      const barTxt = f.barbell.status === "occluded" ? "occluded" : `${f.barbell.status} (${f.barbell.confidence})`;
      ctx.fillText(`Frame #${f.frame_index} · t=${f.timestamp_sec.toFixed(2)}s`, 18, 28);
      ctx.fillText(`Torso: ${torsoTxt} · Bar: ${barTxt}`, 18, 46);
      ctx.fillText(`Side: ${f.active_side} · DepthΔ: ${f.hip_below_knee_px ?? "N/A"}px`, 18, 62);
      ctx.restore();
    };

    const scheduleLoop = () => {
      if (cancelled) return;
      renderOverlay();
      if ("requestVideoFrameCallback" in video) {
        vfcId = (video as HTMLVideoElement & { requestVideoFrameCallback: (cb: () => void) => number }).requestVideoFrameCallback(scheduleLoop);
      } else {
        rafId = requestAnimationFrame(scheduleLoop);
      }
    };

    scheduleLoop();
    video.addEventListener("seeked", renderOverlay);
    video.addEventListener("timeupdate", renderOverlay);
    window.addEventListener("resize", renderOverlay);

    return () => {
      cancelled = true;
      cancelAnimationFrame(rafId);
      if (vfcId && "cancelVideoFrameCallback" in video) {
        (video as HTMLVideoElement & { cancelVideoFrameCallback: (id: number) => void }).cancelVideoFrameCallback(vfcId);
      }
      video.removeEventListener("seeked", renderOverlay);
      video.removeEventListener("timeupdate", renderOverlay);
      window.removeEventListener("resize", renderOverlay);
    };
  }, [frames, suitability.fps, showSkeleton, showBarPath, showMidfoot, showDepthGuide]);

  return (
    <div className="card">
      <div className="video-stage">
        <video ref={videoRef} src={videoUrl} controls playsInline />
        <canvas ref={canvasRef} />
      </div>

      <div className="overlay-controls">
        <label className="toggle-chip">
          <input type="checkbox" checked={showSkeleton} onChange={(e) => setShowSkeleton(e.target.checked)} />
          Skeleton
        </label>
        <label className="toggle-chip">
          <input type="checkbox" checked={showBarPath} onChange={(e) => setShowBarPath(e.target.checked)} />
          Bar Path
        </label>
        <label className="toggle-chip">
          <input type="checkbox" checked={showMidfoot} onChange={(e) => setShowMidfoot(e.target.checked)} />
          Midfoot Plumb
        </label>
        <label className="toggle-chip">
          <input type="checkbox" checked={showDepthGuide} onChange={(e) => setShowDepthGuide(e.target.checked)} />
          Knee Depth Line
        </label>
      </div>

      {reps.length > 0 && (
        <div className="overlay-controls" style={{ marginTop: 10 }}>
          <span style={{ fontSize: "0.82rem", color: "var(--muted)" }}>Jump to bottom:</span>
          {reps.map((r) => (
            <button
              key={r.rep_number}
              type="button"
              className="time-jump"
              onClick={() => {
                if (videoRef.current) {
                  videoRef.current.currentTime = r.bottom_sec;
                  videoRef.current.pause();
                }
              }}
            >
              Rep {r.rep_number} ({r.bottom_sec.toFixed(2)}s)
            </button>
          ))}
        </div>
      )}

      <div className="legend-row">
        <span>● Solid green = Observed landmark</span>
        <span>◌ Dashed yellow = Estimated / low confidence</span>
        <span>— Red trace = Barbell path (breaks when occluded)</span>
        <span>┆ Blue vertical = Midfoot balance line (Frame #{activeFrameIdx})</span>
      </div>
    </div>
  );
};
