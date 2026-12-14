#!/usr/bin/env python3
"""SessionStart hook: Grok reads top-level systemMessage only."""

from __future__ import annotations

import json
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import jit_path  # noqa: E402

jit_path.skill_scripts()
import grok_jit_catalog as jit  # noqa: E402


def main() -> int:
    sys.stdin.read()
    sys.stdout.write(json.dumps(jit.session_start_payload(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
