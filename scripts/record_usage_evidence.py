#!/usr/bin/env python3
"""Record --load-list-json dumps for references/usage.md. Run from the skill root."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import discover_skills as ds  # noqa: E402

DISCOVER = ROOT / "scripts" / "discover_skills.py"
EVIDENCE = ROOT / "references" / "evidence"
FIXTURE_HOME = ROOT / "tests" / "fixtures" / "evidence_catalog"

CASES = [
    {
        "id": "debug",
        "task": "debug skill-orchestrator2",
        "project": ".",
    },
    {
        "id": "write-tests-self",
        "task": "write tests for skill-orchestrator2",
        "project": ".",
    },
    {
        "id": "skill-review",
        "task": "brutally honest review of skill skill-orchestrator2, rate 1-10",
        "project": ".",
    },
    {
        "id": "refine-orchestrator",
        "task": "refining skill-orchestrator2 as product owner",
        "project": ".",
    },
    {
        "id": "nextjs-dashboard",
        "task": "build a nextjs dashboard",
        "project": ".",
    },
    {
        "id": "next-steps-english",
        "task": "deciding the next steps as product owner and an expert",
        "project": ".",
    },
    {
        "id": "drive-root",
        "task": "deciding the next steps as product owner and an expert",
        "project": "__ROOT__",
    },
]


def canonicals(payload: dict[str, Any]) -> list[str]:
    return [str(item.get("canonical") or item.get("name") or "") for item in payload.get("paths") or []]


def redact_evidence_payload(payload: dict[str, Any], home_dir: Path, project_dir: Path) -> dict[str, Any]:
    out = dict(payload)
    redacted_paths = []
    for item in payload.get("paths") or []:
        entry = dict(item)
        if entry.get("skill_md"):
            entry["skill_md"] = ds.redact_path(str(entry["skill_md"]), home_dir, project_dir)
        redacted_paths.append(entry)
    out["paths"] = redacted_paths
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Record portable or live --load-list-json evidence.")
    parser.add_argument("--live", action="store_true", help="Run against the local host catalog (stdout only unless --write).")
    parser.add_argument("--write", action="store_true", help="Write evidence files when using --live.")
    args = parser.parse_args()

    use_live = bool(args.live)
    should_write = (not use_live) or args.write
    home_dir = Path.home() if use_live else FIXTURE_HOME

    if should_write:
        EVIDENCE.mkdir(parents=True, exist_ok=True)

    index: dict[str, Any] = {"schema": 2, "mode": "live" if use_live else "fixture", "cases": []}
    for case in CASES:
        is_root = case["project"] == "__ROOT__"
        if is_root:
            project_arg = str(Path(os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/")
            project_dir = Path(project_arg)
        else:
            project_arg = "."
            project_dir = ROOT

        rel_args = [
            "scripts/discover_skills.py",
            "--project",
            "__ROOT__" if is_root else ".",
            "--task",
            case["task"],
            "--load-list-json",
        ]
        if not use_live:
            rel_args.extend(["--no-cache", "--home-override", "tests/fixtures/evidence_catalog"])

        cmd = [sys.executable, str(DISCOVER), "--project", project_arg, "--task", case["task"], "--load-list-json"]
        if not use_live:
            cmd.extend(["--no-cache", "--home-override", str(FIXTURE_HOME)])

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            cwd=str(ROOT),
        )
        if proc.returncode != 0:
            print(proc.stderr, file=sys.stderr)
            return proc.returncode

        try:
            payload = json.loads(proc.stdout.strip() or "{}")
        except json.JSONDecodeError:
            payload = {}

        if not use_live:
            payload = redact_evidence_payload(payload, home_dir, project_dir)

        if should_write:
            dest = EVIDENCE / f"{case['id']}.json"
            dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

        index["cases"].append(
            {
                "id": case["id"],
                "task": case["task"],
                "project": "__ROOT__" if is_root else ".",
                "file": f"references/evidence/{case['id']}.json",
                "exit_code": proc.returncode,
                "gap": bool(payload.get("gap")),
                "canonical": canonicals(payload),
                "args": rel_args,
            }
        )

    if should_write:
        (EVIDENCE / "index.json").write_text(
            json.dumps(index, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    print(json.dumps({"status": "wrote" if should_write else "verified", "mode": index["mode"], "cases": len(index["cases"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
