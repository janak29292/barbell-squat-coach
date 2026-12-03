import React from "react";
import type { SkillDoc } from "../types";

interface SkillDrawerProps {
  skill: SkillDoc | null;
  error: string | null;
  onClose: () => void;
}

export const SkillDrawer: React.FC<SkillDrawerProps> = ({ skill, error, onClose }) => {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
          <div>
            <h2 style={{ margin: 0, fontSize: "1.1rem" }}>Active Document-Derived Agent Skill</h2>
            {skill && (
              <div style={{ fontSize: "0.8rem", color: "var(--muted)", marginTop: 2 }}>
                {skill.path} · hash <code>{skill.sha256_short}</code>
              </div>
            )}
          </div>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
        </div>

        {error && <div className="banner error">{error}</div>}
        {!skill && !error && <p style={{ color: "var(--muted)" }}>Loading active SKILL.md...</p>}
        {skill && <pre className="skill-pre">{skill.content}</pre>}
      </div>
    </div>
  );
};
