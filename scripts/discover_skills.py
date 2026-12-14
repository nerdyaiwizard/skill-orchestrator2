#!/usr/bin/env python3
"""CLI entrypoint & backwards-compatible facade for skill-orchestrator2."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from orchestrator_core import *  # noqa: E402, F401, F403
from orchestrator_core import (  # noqa: E402, F401
    _distinctive_reason_parts,
    _parse_pyproject_deps_regex,
    atomic_write_text,
    compact_payload,
    discover_skills,
    emit_load_list,
    fingerprint_project,
    init_ledger,
    load_state_json,
    log_handoff,
    mark_gate,
    probe_environment,
    save_state_json,
    state_json_path,
)


def dump_live_fixture(skills: list[dict[str, Any]], dest: Path) -> dict[str, Any]:
    rows = [
        {
            "name": item.get("name", ""),
            "description": item.get("description", ""),
            "scope": item.get("scope", ""),
            "trust": item.get("trust", ""),
        }
        for item in skills
    ]
    atomic_write_text(dest, json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
    return {"status": "wrote", "path": str(dest.resolve()), "count": len(rows)}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Discover agent skills and custom agents, parse manifests, probe environment, and manage orchestrator ledger."
    )
    parser.add_argument("--project", default=".", help="Path to active project root.")
    parser.add_argument("--task", default="", help="Short task summary for relevance ranking and bundle boosts.")
    parser.add_argument("--compact", action="store_true", help="Deprecated: compact JSON is the default.")
    parser.add_argument("--full", action="store_true", help="Emit the unpruned catalog JSON (debug only).")
    parser.add_argument("--full-catalog", action="store_true", help="Include score-0 skills in compact catalog.")
    parser.add_argument(
        "--antigravity-only",
        action="store_true",
        help="Skip Codex, Claude, Grok, Cursor, and extra plugin trees. Gemini/Antigravity dirs only.",
    )
    parser.add_argument("--reset-gates", action="store_true", help="Clear gate attempts and circuit_open in JSON ledger.")
    parser.add_argument("--init-ledger", action="store_true", help="Initialize .agent-state/orchestrator.md and local git exclude.")
    parser.add_argument("--force-ledger", action="store_true", help="Overwrite an existing orchestrator ledger.")
    parser.add_argument("--objective", default="", help="Objective line recorded when using --init-ledger.")
    parser.add_argument("--mark-gate", default="", help="Gate key to update (build, tests, runtime, security, or custom).")
    parser.add_argument("--gate-status", default="", help="Required with --mark-gate: pass | fail | skip | pending.")
    parser.add_argument("--evidence", default="", help="Command output / exit code evidence for --mark-gate.")
    parser.add_argument(
        "--run",
        default="",
        help="Command to execute for --mark-gate pass|fail (no shell). Required for pass/fail. cwd is --project.",
    )
    parser.add_argument("--no-cache", action="store_true", help="Skip the skill-record mtime cache.")
    parser.add_argument("--load-list", action="store_true", help="Print absolute SKILL.md paths for plan.must_load.")
    parser.add_argument(
        "--load-list-json",
        action="store_true",
        help="Print JSON {schema, gap, hint, paths:[...]} with absolute paths.",
    )
    parser.add_argument(
        "--dump-live-fixture",
        default="",
        help="Write name/description/scope/trust JSON (no skill bodies) for eval fixture refresh.",
    )
    parser.add_argument("--log-handoff", action="store_true", help="Append a 5-field handoff record to the state ledger.")
    parser.add_argument("--phase", default="Phase", help="Phase name for --log-handoff.")
    parser.add_argument("--files", default="", help="Files touched for --log-handoff.")
    parser.add_argument("--interfaces", default="", help="Interfaces/env vars locked for --log-handoff.")
    parser.add_argument("--commands", default="", help="Commands run + exit codes for --log-handoff.")
    parser.add_argument("--risks", default="", help="Active risks for --log-handoff.")
    parser.add_argument("--next-inputs", default="", help="Inputs required by next phase for --log-handoff.")
    parser.add_argument("--home-override", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()

    project_dir = Path(args.project).resolve()
    if not project_dir.is_dir():
        print(json.dumps({"error": f"Project path not found: {project_dir}"}), file=sys.stderr)
        return 1

    exclusive = [args.init_ledger, bool(args.mark_gate), args.log_handoff, args.reset_gates]
    if sum(1 for flag in exclusive if flag) > 1:
        print(json.dumps({"error": "Pass only one of --init-ledger, --mark-gate, --log-handoff, --reset-gates"}), file=sys.stderr)
        return 2

    home_dir = Path(args.home_override).resolve() if args.home_override else Path.home()
    skill_root = Path(__file__).resolve().parent.parent
    project_info = fingerprint_project(project_dir)
    repo_root_str = project_info.get("git", {}).get("repo_root")
    repo_root = Path(repo_root_str).resolve() if repo_root_str else None

    if args.reset_gates:
        state = load_state_json(project_dir)
        state["gate_attempts"] = {}
        state["circuit_open"] = []
        save_state_json(project_dir, state)
        print(json.dumps({"status": "reset", "ledger_path": str(state_json_path(project_dir))}, indent=2, ensure_ascii=False))
        return 0

    if args.init_ledger:
        result = init_ledger(
            project_dir=project_dir,
            objective=args.objective or args.task,
            project_info=project_info,
            force=args.force_ledger,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    if args.mark_gate:
        if not args.gate_status.strip():
            print(json.dumps({"error": "--gate-status is required with --mark-gate (pass|fail|skip|pending)"}), file=sys.stderr)
            return 2
        try:
            result = mark_gate(
                project_dir=project_dir,
                project_info=project_info,
                gate_key=args.mark_gate,
                status=args.gate_status,
                evidence=args.evidence,
                run_command=args.run,
            )
        except ValueError as exc:
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    if args.log_handoff:
        result = log_handoff(
            project_dir=project_dir,
            project_info=project_info,
            phase=args.phase,
            files=args.files,
            interfaces=args.interfaces,
            commands=args.commands,
            risks=args.risks,
            next_inputs=args.next_inputs,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    payload: dict[str, Any] = {
        "project": project_info,
        "environment": probe_environment(project_dir, home_dir, repo_root=repo_root),
        "catalog": discover_skills(
            project_dir=project_dir,
            home_dir=home_dir,
            skill_root=skill_root,
            detected_stack=project_info["detected_stack"],
            task_text=args.task,
            include_external=not args.antigravity_only,
            repo_root=repo_root,
            use_cache=not args.no_cache,
        ),
    }
    if args.dump_live_fixture:
        result = dump_live_fixture(payload["catalog"].get("skills") or [], Path(args.dump_live_fixture))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    if args.load_list or args.load_list_json:
        listing = emit_load_list(
            payload["catalog"].get("skills") or [],
            task_text=args.task,
            agents=payload["catalog"].get("agents") or [],
        )
        if args.load_list_json:
            print(json.dumps(listing, indent=2, ensure_ascii=False))
        else:
            for item in listing["paths"]:
                print(item["skill_md"])
        return 0
    output = (
        payload
        if args.full
        else compact_payload(
            payload, full_catalog=args.full_catalog, home_dir=home_dir, task_text=args.task
        )
    )
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
