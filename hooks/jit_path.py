#!/usr/bin/env python3
"""Locate skill-orchestrator2 scripts/ from the skill tree or a Grok hooks copy."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT_ENV = "SKILL_ORCHESTRATOR_ROOT"
MARKER = "grok_jit_catalog.py"


def _has_scripts(root: Path) -> bool:
    return (root / "scripts" / MARKER).is_file()


def candidate_roots() -> list[Path]:
    here = Path(__file__).resolve().parent
    grok = here.parent
    home = Path.home()
    env = os.environ.get(ROOT_ENV, "").strip()
    out: list[Path] = []
    if env:
        out.append(Path(env))
    out.extend(
        [
            grok,
            here,
            grok / "imported-cli-skills" / "skill-orchestrator2",
            grok / "imported-cli-skills" / "skill-orchestrator",
            home / ".grok" / "imported-cli-skills" / "skill-orchestrator2",
            home / ".grok" / "imported-cli-skills" / "skill-orchestrator",
            home / ".gemini" / "skills" / "skill-orchestrator2",
            home / ".gemini" / "config" / "skills" / "skill-orchestrator",
        ]
    )
    return out


def skill_root() -> Path:
    for root in candidate_roots():
        if _has_scripts(root):
            return root
    raise ImportError(
        "grok_jit_catalog.py not found. Set SKILL_ORCHESTRATOR_ROOT to the skill directory."
    )


def skill_scripts() -> Path:
    scripts = skill_root() / "scripts"
    path = str(scripts)
    if path not in sys.path:
        sys.path.insert(0, path)
    return scripts
