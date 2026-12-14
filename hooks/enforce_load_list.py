#!/usr/bin/env python3
"""PreToolUse hook: deny off-list SKILL.md reads; inject the closed load list."""

from __future__ import annotations

import json
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import jit_path  # noqa: E402

jit_path.skill_scripts()
import grok_jit_catalog as jit  # noqa: E402


def main() -> int:
    raw = sys.stdin.read()
    try:
        event = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        event = {}
    state = jit.load_state(jit.state_path())
    payload = jit.enforce_pretool(event, state)
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
