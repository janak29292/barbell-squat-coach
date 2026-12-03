import React, { useMemo, useState } from "react";
import type { AnalysisResult, SquatFinding } from "../types";

interface FindingsPanelProps {
  result: AnalysisResult;
  onJumpToTime: (timeSec: number) => void;
}

const RESULT_LABEL: Record<SquatFinding["result"], string> = {
  meets_standard: "Meets Standard",
  does_not_meet_standard: "Does Not Meet",
  cannot_assess: "Cannot Assess",
};

export const FindingsPanel: React.FC<FindingsPanelProps> = ({ result, onJumpToTime }) => {
  const { assessment, suitability, reps } = result;
  const [selectedTab, setSelectedTab] = useState<string>("all");

  const repNumbers = useMemo(() => {
    const nums = new Set<number>();
    for (const f of assessment.findings) {
      if (f.repetition > 0) nums.add(f.repetition);
    }
    return Array.from(nums).sort((a, b) => a - b);
  }, [assessment.findings]);

  const filteredFindings = useMemo(() => {
    if (selectedTab === "all") return assessment.findings;
    if (selectedTab === "set") return assessment.findings.filter((f) => f.scope === "set_level" || f.repetition === 0);
    const repId = Number(selectedTab);
    return assessment.findings.filter((f) => f.repetition === repId);
  }, [assessment.findings, selectedTab]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <h2 style={{ margin: 0, fontSize: "1.12rem" }}>Assessment Summary</h2>
          <span className="pill">
            {reps.length} Rep(s) · Skill v{result.skill_version_hash}
            {result.model_used ? ` · ${result.model_used}` : ""}
          </span>
        </div>

        <p style={{ margin: "10px 0", fontSize: "0.92rem" }}>{assessment.overall_summary}</p>
        <p style={{ margin: "0 0 10px", fontSize: "0.84rem", color: "var(--muted)" }}>
          <strong>Recording suitability:</strong> {assessment.video_suitability_summary}
        </p>

        {suitability.warnings.length > 0 && (
          <div className="banner warn" style={{ marginBottom: 10 }}>
            <strong>CV & Framing Warnings:</strong>
            <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
              {suitability.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </div>
        )}

        {assessment.top_priorities.length > 0 && (
          <div style={{ marginTop: 8 }}>
            <strong style={{ fontSize: "0.86rem" }}>Top Actionable Priorities:</strong>
            <ul className="checklist" style={{ marginTop: 4 }}>
              {assessment.top_priorities.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        )}

        {assessment.unassessable_notes.length > 0 && (
          <div className="uncertainty-box">
            <strong>Out of Scope / Unassessable in Side View:</strong>{" "}
            {assessment.unassessable_notes.join(" · ")}
          </div>
        )}
      </div>

      <div className="card">
        <h3 style={{ margin: 0, fontSize: "1.02rem" }}>Structured Findings ({filteredFindings.length})</h3>
        <div className="rep-tabs">
          <button
            type="button"
            className={`tab-btn ${selectedTab === "all" ? "active" : ""}`}
            onClick={() => setSelectedTab("all")}
          >
            All ({assessment.findings.length})
          </button>
          <button
            type="button"
            className={`tab-btn ${selectedTab === "set" ? "active" : ""}`}
            onClick={() => setSelectedTab("set")}
          >
            Set / Setup
          </button>
          {repNumbers.map((num) => (
            <button
              key={num}
              type="button"
              className={`tab-btn ${selectedTab === String(num) ? "active" : ""}`}
              onClick={() => setSelectedTab(String(num))}
            >
              Rep {num}
            </button>
          ))}
        </div>

        {filteredFindings.map((f, idx) => (
          <div key={idx} className="finding-card">
            <div className="finding-head">
              <div>
                <div style={{ fontWeight: 600, fontSize: "0.95rem" }}>
                  {f.repetition > 0 ? `Rep ${f.repetition} · ` : "Set Level · "}
                  {f.criterion}
                </div>
                <div className="meta-row" style={{ marginTop: 4, marginBottom: 0 }}>
                  <span>{f.source_section}</span>
                  {f.timestamp_sec !== null && (
                    <button
                      type="button"
                      className="time-jump"
                      onClick={() => onJumpToTime(f.timestamp_sec!)}
                    >
                      Jump to {f.timestamp_sec.toFixed(2)}s
                      {f.frame_index !== null ? ` (#${f.frame_index})` : ""}
                    </button>
                  )}
                </div>
              </div>
              <span className={`badge ${f.result}`}>{RESULT_LABEL[f.result]}</span>
            </div>

            <div className="finding-detail">
              <strong>Observed:</strong> {f.observed_measurement}
            </div>
            <div className="finding-detail">
              <strong>Explanation:</strong> {f.explanation}
            </div>
            <div className="finding-detail">
              <strong>Actionable cue:</strong> {f.actionable_feedback}
            </div>
            {f.uncertainty && (
              <div className="uncertainty-box">
                <strong>Uncertainty / Limitation:</strong> {f.uncertainty}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
