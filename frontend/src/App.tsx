import React, { useEffect, useRef, useState } from "react";
import {
  ensureSession,
  fetchActiveSkill,
  fetchAuthorizedVideoUrl,
  fetchHealth,
  fetchJobResult,
  subscribeJobEvents,
  uploadVideoForAnalysis,
} from "./api";
import { AnnotatedPlayer } from "./components/AnnotatedPlayer";
import { FindingsPanel } from "./components/FindingsPanel";
import { ProcessingTimeline } from "./components/ProcessingTimeline";
import { SkillDrawer } from "./components/SkillDrawer";
import { UploadStage } from "./components/UploadStage";
import type { AnalysisResult, HealthStatus, JobEvent, ModelOption, SkillDoc } from "./types";

const DEFAULT_MODELS: ModelOption[] = [
  { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite (Default — Fast & reliable on free tier)" },
  { id: "gemini-4-hydrogen", label: "Gemini 4 Hydrogen (Higher reasoning; may hit free-tier spikes)" },
  { id: "gemini-3.8-flash", label: "Gemini 3.8 Flash (Full Flash; may hit free-tier spikes)" },
];

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [selectedModel, setSelectedModel] = useState<string>("gemini-3.5-flash-lite");
  const [sessionError, setSessionError] = useState<string | null>(null);

  const [mode, setMode] = useState<"upload" | "processing" | "results">("upload");
  const [uploadPct, setUploadPct] = useState(0);
  const [currentStage, setCurrentStage] = useState("uploading");
  const [progressPct, setProgressPct] = useState(0);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [thinkingText, setThinkingText] = useState("");
  const [jobError, setJobError] = useState<string | null>(null);

  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const [seekRequest, setSeekRequest] = useState<{ timeSec: number; nonce: number } | null>(null);

  const [skillOpen, setSkillOpen] = useState(false);
  const [skillDoc, setSkillDoc] = useState<SkillDoc | null>(null);
  const [skillError, setSkillError] = useState<string | null>(null);

  const unsubRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    fetchHealth()
      .then((h) => {
        setHealth(h);
        if (h.gemini_model) setSelectedModel(h.gemini_model);
      })
      .catch(() => {});
    ensureSession().catch((err) => setSessionError(err instanceof Error ? err.message : "Session error"));
    return () => {
      unsubRef.current?.();
      if (videoUrl) URL.revokeObjectURL(videoUrl);
    };
  }, []);

  const resetAll = () => {
    unsubRef.current?.();
    unsubRef.current = null;
    if (videoUrl) {
      URL.revokeObjectURL(videoUrl);
      setVideoUrl(null);
    }
    setResult(null);
    setEvents([]);
    setThinkingText("");
    setJobError(null);
    setUploadPct(0);
    setProgressPct(0);
    setCurrentStage("uploading");
    setMode("upload");
  };

  const handleOpenSkill = async () => {
    setSkillOpen(true);
    setSkillError(null);
    try {
      const doc = await fetchActiveSkill();
      setSkillDoc(doc);
    } catch (err) {
      setSkillError(err instanceof Error ? err.message : "Failed to load skill");
    }
  };

  const handleSelectFile = async (file: File) => {
    resetAll();
    setMode("processing");
    setCurrentStage("uploading");

    try {
      const jobId = await uploadVideoForAnalysis(file, selectedModel, (pct) => setUploadPct(pct));
      setCurrentStage("validating");

      unsubRef.current = await subscribeJobEvents(
        jobId,
        async (ev) => {
          if (ev.type === "thinking") {
            setThinkingText((prev) => prev + ev.message);
            return;
          }
          setEvents((prev) => [...prev, ev]);
          setCurrentStage(ev.stage);
          if (typeof ev.progress_pct === "number") {
            setProgressPct(ev.progress_pct);
          }
          if (ev.type === "error") {
            setJobError(ev.message);
            return;
          }
          if (ev.type === "complete") {
            try {
              const [resData, authorizedVideo] = await Promise.all([
                fetchJobResult(jobId),
                fetchAuthorizedVideoUrl(jobId),
              ]);
              setResult(resData);
              setVideoUrl(authorizedVideo);
              setMode("results");
            } catch (loadErr) {
              setJobError(loadErr instanceof Error ? loadErr.message : "Failed to load analysis artifacts.");
            }
          }
        },
        (connErr) => setJobError(connErr),
      );
    } catch (err) {
      setJobError(err instanceof Error ? err.message : "Failed to start analysis.");
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h1>Barbell Squat Side-View Coach</h1>
          <p>Document-grounded biomechanical assessment with honest uncertainty tracking</p>
        </div>
        <div className="topbar-actions">
          <button type="button" className="btn" onClick={handleOpenSkill}>
            Inspect Active Skill
          </button>
          {mode !== "upload" && (
            <button type="button" className="btn btn-primary" onClick={resetAll}>
              Analyze Another Video
            </button>
          )}
        </div>
      </header>

      {sessionError && <div className="banner error">{sessionError}</div>}

      {health && !health.pose_model_ready && (
        <div className="banner warn">
          <strong>Setup Notice:</strong> {health.pose_model_note}
        </div>
      )}

      {health && !health.gemini_configured && (
        <div className="banner warn">
          <strong>GEMINI_API_KEY not set:</strong> Video normalization and tracking will run, but AI assessment requires
          a free Google AI Studio key in your environment or <code>.env</code>.
        </div>
      )}

      {mode === "upload" && (
        <UploadStage
          disabled={Boolean(sessionError)}
          models={health?.supported_models?.length ? health.supported_models : DEFAULT_MODELS}
          selectedModel={selectedModel}
          onSelectModel={setSelectedModel}
          onSelectFile={handleSelectFile}
        />
      )}

      {mode === "processing" && (
        <ProcessingTimeline
          uploadPct={uploadPct}
          currentStage={currentStage}
          progressPct={progressPct}
          events={events}
          thinkingText={thinkingText}
          error={jobError}
          onReset={resetAll}
        />
      )}

      {mode === "results" && result && videoUrl && (
        <div className="workspace-grid">
          <AnnotatedPlayer
            videoUrl={videoUrl}
            suitability={result.suitability}
            frames={result.frames}
            reps={result.reps}
            seekRequest={seekRequest}
          />
          <FindingsPanel
            result={result}
            onJumpToTime={(timeSec) => setSeekRequest({ timeSec, nonce: Date.now() })}
          />
        </div>
      )}

      {skillOpen && (
        <SkillDrawer skill={skillDoc} error={skillError} onClose={() => setSkillOpen(false)} />
      )}
    </div>
  );
}
