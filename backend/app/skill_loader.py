"""Dynamic loader for the externalized, document-derived squat assessment skill."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LoadedSkill:
    path: Path
    content: str
    sha256_short: str


def load_skill(skill_path: Path) -> LoadedSkill:
    """Read SKILL.md fresh from disk so rule updates apply immediately without code changes."""
    if not skill_path.exists():
        raise FileNotFoundError(f"Skill file not found at {skill_path}")
    text = skill_path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return LoadedSkill(path=skill_path, content=text, sha256_short=digest)
