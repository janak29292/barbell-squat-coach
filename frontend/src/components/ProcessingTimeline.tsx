import React, { useEffect, useRef, useState } from "react";
import type { JobEvent } from "../types";

interface ProcessingTimelineProps {
  uploadPct: number;
  currentStage: string;
  progressPct: number;
  events: JobEvent[];
  thinkingText: string;
  error: string | null;
  onReset: () => void;
}

const STAGES = [
  { id: "uploading", label: "1. Upload" },
  { id: "validating", label: "2. Validate File" },
  { id: "normalizing", label: "3. Probe & Normalize" },
  { id: "tracking_pose", label: "4. Pose Landmarks" },
  { id: "tracking_barbell", label: "5. Barbell Path" },
  { id: "segmenting_reps", label: "6. Rep Segmentation" },
  { id: "assessing_with_skill", label: "7. AI Skill Review" },
];

export const ProcessingTimeline: React.FC<ProcessingTimelineProps> = ({
  uploadPct,
  currentStage,
  progressPct,
  events,
  thinkingText,
  error,
  onReset,
}) => {
  const [showThinking, setShowThinking] = useState(true);
  const eventsEndRef = useRef<HTMLDivElement | null>(null);
  const thinkEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    eventsEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events.length]);

  useEffect(() => {
    if (showThinking) {
      thinkEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [thinkingText, showThinking]);

  const activeIdx = STAGES.findIndex((s) => s.id === currentStage);
  const effectivePct = currentStage === "uploading" ? Math.min(4, (uploadPct / 100) * 4) : progressPct;

  return (
    <div className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h2 style={{ margin: 0, fontSize: "1.15rem" }}>
            {error ? "Processing Failed" : "Analyzing Squat Video..."}
          </h2>
          <p style={{ margin: "4px 0 0", color: "var(--muted)", fontSize: "0.86rem" }}>
            {currentStage === "uploading"
              ? `Uploading video (${uploadPct}%)...`
              : events[events.length - 1]?.message || "Initializing pipeline..."}
          </p>
        </div>
        <div style={{ fontWeight: 600, fontSize: "0.95rem", color: "var(--accent)" }}>
          {Math.round(effectivePct)}%
        </div>
      </div>

      <div className="progress-bar-track">
        <div className="progress-bar-fill" style={{ width: `${Math.max(2, effectivePct)}%` }} />
      </div>

      <div className="stage-list">
        {STAGES.map((st, idx) => {
          const isDone = activeIdx > idx || currentStage === "complete";
          const isActive = activeIdx === idx && !error;
          return (
            <div key={st.id} className={`stage-chip ${isDone ? "done" : ""} ${isActive ? "active" : ""}`}>
              <div>{st.label}</div>
              <div style={{ fontSize: "0.74rem", color: "var(--muted)", marginTop: 2 }}>
                {isDone ? "Done" : isActive ? "In progress..." : "Pending"}
              </div>
            </div>
          );
        })}
      </div>

      {error && (
        <div className="banner error" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <span>{error}</span>
          <button type="button" className="btn" onClick={onReset}>
            Try Another Video
          </button>
        </div>
      )}

      <div className="log-split">
        <div>
          <div style={{ fontSize: "0.84rem", fontWeight: 600, marginBottom: 6 }}>
            Early Video & CV Pipeline Feed
          </div>
          <div className="terminal-box">
            {events
              .filter((ev) => ev.type !== "thinking")
              .map((ev) => (
                <div key={ev.id} className={`event-line ${ev.type}`}>
                  [{ev.stage}] {ev.message}
                </div>
              ))}
            <div ref={eventsEndRef} />
          </div>
        </div>

        <div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
            <span style={{ fontSize: "0.84rem", fontWeight: 600 }}>Live Agent Thinking Process</span>
            <button
              type="button"
              className="btn"
              style={{ padding: "2px 8px", fontSize: "0.75rem" }}
              onClick={() => setShowThinking((v) => !v)}
            >
              {showThinking ? "Hide" : "Show"}
            </button>
          </div>
          {showThinking && (
            <div className="terminal-box">
              {thinkingText || "Waiting for CV telemetry before Gemini skill evaluation begins..."}
              <div ref={thinkEndRef} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
