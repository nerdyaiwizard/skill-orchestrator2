#!/usr/bin/env python3
"""UserPromptSubmit hook: persist the closed load list. additionalContext is for hosts that honor it."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import jit_path  # noqa: E402

SCRIPTS = jit_path.skill_scripts()
import grok_jit_catalog as jit  # noqa: E402

DISCOVER = SCRIPTS / "discover_skills.py"


def extract_prompt(event: dict) -> str:
    for key in ("prompt", "user_prompt", "text", "message"):
        val = event.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    if isinstance(event.get("prompt_text"), str):
        return event["prompt_text"].strip()
    return ""


def main() -> int:
    raw = sys.stdin.read()
    try:
        event = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        event = {}
    prompt = extract_prompt(event)
    cwd = event.get("cwd") or event.get("workspace_root") or str(Path.cwd())
    project = cwd if Path(str(cwd)).is_dir() else str(Path.cwd())
    listing = {"gap": True, "paths": [], "hint": "Write a 5-line micro-spec."}
    if prompt and DISCOVER.is_file():
        proc = subprocess.run(
            [sys.executable, str(DISCOVER), "--project", project, "--task", prompt, "--load-list-json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                listing = json.loads(proc.stdout)
            except json.JSONDecodeError:
                pass
    prev = jit.load_state(jit.state_path())
    listing = jit.apply_sticky(prev, listing, project)
    state = {
        "cwd": project,
        "task": prompt,
        "gap": bool(listing.get("gap")),
        "hint": listing.get("hint"),
        "paths": listing.get("paths") or [],
    }
    jit.write_state(jit.state_path(), state)
    ctx = jit.format_load_list_text(state)
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": ctx,
        }
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
