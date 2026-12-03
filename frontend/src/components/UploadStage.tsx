import React, { useRef, useState } from "react";
import type { ModelOption } from "../types";

interface UploadStageProps {
  disabled: boolean;
  models: ModelOption[];
  selectedModel: string;
  onSelectModel: (modelId: string) => void;
  onSelectFile: (file: File) => void;
}

const ALLOWED_EXTS = [".mp4", ".mov", ".webm", ".m4v"];
const MAX_MB = 100;

export const UploadStage: React.FC<UploadStageProps> = ({
  disabled,
  models,
  selectedModel,
  onSelectModel,
  onSelectFile,
}) => {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [clientError, setClientError] = useState<string | null>(null);

  const validateAndEmit = (file: File) => {
    setClientError(null);
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXTS.some((ext) => lower.endsWith(ext))) {
      setClientError("Unsupported file format. Please upload an MP4, MOV, or WebM video.");
      return;
    }
    if (file.size > MAX_MB * 1024 * 1024) {
      setClientError(`File size (${(file.size / (1024 * 1024)).toFixed(1)} MB) exceeds the ${MAX_MB} MB limit.`);
      return;
    }
    onSelectFile(file);
  };

  return (
    <div className="upload-grid">
      <div className="card">
        <div
          className={`dropzone ${dragging ? "dragging" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            if (!disabled) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            if (disabled) return;
            const f = e.dataTransfer.files?.[0];
            if (f) validateAndEmit(f);
          }}
        >
          <h2>Upload a Side-View Barbell Squat Video</h2>
          <p>
            Analyzes body landmarks, barbell path vs. midfoot, repetition depth, and torso/hip-drive mechanics
            strictly against the reference standard.
          </p>
          <input
            ref={inputRef}
            type="file"
            accept=".mp4,.mov,.webm,.m4v,video/mp4,video/quicktime,video/webm"
            style={{ display: "none" }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) validateAndEmit(f);
              e.target.value = "";
            }}
          />
          <div className="model-picker">
            <label htmlFor="gemini-model-select">Assessment Model (Free Tier):</label>
            <select
              id="gemini-model-select"
              className="model-select"
              value={selectedModel}
              disabled={disabled}
              onChange={(e) => onSelectModel(e.target.value)}
            >
              {models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            className="btn btn-primary"
            disabled={disabled}
            onClick={() => inputRef.current?.click()}
          >
            Choose Squat Video
          </button>

          <div className="spec-pills">
            <span className="pill">Formats: MP4, MOV, WebM</span>
            <span className="pill">Max Duration: 60s</span>
            <span className="pill">Max Size: 100 MB</span>
            <span className="pill">Multiple Reps Supported</span>
          </div>
        </div>

        {clientError && <div className="banner error" style={{ marginTop: 14, marginBottom: 0 }}>{clientError}</div>}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0, marginBottom: 8 }}>Recording Requirements</h3>
        <ul className="checklist">
          <li>
            <strong>True side profile:</strong> Film roughly perpendicular to the lifter so hip crease, knee, ankle,
            shoe sole, and barbell path are visible.
          </li>
          <li>
            <strong>Full body in frame:</strong> Keep head through shoe soles inside the frame at both standing and
            bottom positions.
          </li>
          <li>
            <strong>Stationary camera:</strong> Tripod or resting phone avoids floor-reference drift during bar-path
            tracking.
          </li>
          <li>
            <strong>Honest uncertainty:</strong> Side-view video cannot verify stance width, toe-out angle, or lateral
            knee tracking—these will be marked <em>Cannot Assess</em> automatically.
          </li>
        </ul>
      </div>
    </div>
  );
};
