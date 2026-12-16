"""Atomic state ledger, verification gate runner, and 3-strike circuit breaker."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .constants import (
    CIRCUIT_BREAKER_LIMIT,
    DESTRUCTIVE_INLINE_RE,
    EVIDENCE_TIMEOUT_SEC,
    RUN_DENYLIST,
    RUN_INLINE_EVAL_FLAGS,
    RUN_SHELL_WRAPPERS,
    STANDARD_GATES,
)


def atomic_write_text(path: Path, content: str) -> None:
    """Write UTF-8 LF text atomically via temp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = fh.name
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, str(path))
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def split_run_command(command: str) -> list[str]:
    raw = command.strip()
    if not raw:
        raise ValueError("--run command is empty")
    argv = shlex.split(raw, posix=False)
    cleaned: list[str] = []
    for tok in argv:
        if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in {'"', "'"}:
            cleaned.append(tok[1:-1])
        else:
            cleaned.append(tok)
    argv = cleaned
    if not argv:
        raise ValueError("--run command is empty")
    exe = Path(argv[0]).name.lower()
    stem = Path(exe).stem.lower()
    if stem in RUN_DENYLIST or exe in RUN_DENYLIST:
        raise ValueError(f"Refusing to run denylisted command: {argv[0]}")
    if stem in RUN_SHELL_WRAPPERS or exe in RUN_SHELL_WRAPPERS:
        raise ValueError(f"Refusing shell wrapper in --run: {argv[0]}")
    for tok in argv[1:]:
        if tok.lower() in RUN_INLINE_EVAL_FLAGS:
            raise ValueError(f"Refusing inline eval flag in --run: {tok}")
    if DESTRUCTIVE_INLINE_RE.search(raw):
        raise ValueError("Refusing destructive pattern in --run command")
    return argv


def run_evidence_command(command: str, cwd: Path, timeout: int = EVIDENCE_TIMEOUT_SEC) -> dict[str, Any]:
    argv = split_run_command(command)
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
    except FileNotFoundError as exc:
        raise ValueError(f"Command not found: {argv[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Command timed out after {timeout}s: {command}") from exc
    tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-500:]
    return {
        "argv": argv,
        "returncode": int(proc.returncode),
        "output_tail": tail,
    }


def ensure_local_git_exclude(project_dir: Path, git_info: dict[str, Any], entry: str = ".agent-state/") -> bool:
    """Append local ignore rule to <git-common-dir>/info/exclude without modifying .gitignore."""
    del project_dir
    common_dir_str = git_info.get("git_common_dir")
    if not common_dir_str:
        return False
    common_dir = Path(common_dir_str)
    if not common_dir.is_dir():
        return False
    exclude_path = common_dir / "info" / "exclude"
    exclude_path.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude_path.read_text(encoding="utf-8", errors="replace") if exclude_path.is_file() else ""
    lines = [line.strip() for line in existing.splitlines()]
    if entry in lines:
        return True
    prefix = "" if (not existing or existing.endswith("\n")) else "\n"
    atomic_write_text(exclude_path, f"{existing}{prefix}# Added by skill-orchestrator2 (local only)\n{entry}\n")
    return True


def state_json_path(project_dir: Path) -> Path:
    return project_dir / ".agent-state" / "orchestrator.json"


def load_state_json(project_dir: Path) -> dict[str, Any]:
    path = state_json_path(project_dir)
    empty: dict[str, Any] = {"gate_attempts": {}, "circuit_open": [], "gates": {}}
    if not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict):
        return empty
    data.setdefault("gate_attempts", {})
    data.setdefault("circuit_open", [])
    data.setdefault("gates", {})
    if not isinstance(data["gate_attempts"], dict):
        data["gate_attempts"] = {}
    if not isinstance(data["circuit_open"], list):
        data["circuit_open"] = []
    if not isinstance(data["gates"], dict):
        data["gates"] = {}
    return data


def save_state_json(project_dir: Path, data: dict[str, Any]) -> None:
    payload = {
        "updated_utc": utc_now(),
        "gate_attempts": data.get("gate_attempts", {}),
        "circuit_open": data.get("circuit_open", []),
        "gates": data.get("gates", {}),
    }
    atomic_write_text(state_json_path(project_dir), json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def touch_ledger_timestamp(text: str) -> str:
    now_iso = utc_now()
    if re.search(r"^- \*\*Updated \(UTC\):\*\* .*$", text, re.MULTILINE):
        return re.sub(
            r"^- \*\*Updated \(UTC\):\*\* .*$",
            f"- **Updated (UTC):** {now_iso}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    return text


def init_ledger(
    project_dir: Path,
    objective: str,
    project_info: dict[str, Any],
    force: bool = False,
    reset_circuit: bool = True,
) -> dict[str, Any]:
    state_dir = project_dir / ".agent-state"
    ledger_path = state_dir / "orchestrator.md"
    git_info = project_info.get("git", {})
    excluded = ensure_local_git_exclude(project_dir, git_info, ".agent-state/")

    if ledger_path.is_file() and not force:
        circuit_reset = False
        if reset_circuit:
            state = load_state_json(project_dir)
            state["gate_attempts"] = {}
            state["circuit_open"] = []
            save_state_json(project_dir, state)
            circuit_reset = True
        return {
            "status": "exists",
            "circuit_reset": circuit_reset,
            "ledger_path": str(ledger_path.resolve()),
            "git_exclude_updated": excluded,
        }

    stack_list = ", ".join(sorted(project_info.get("detected_stack", {}).keys())) or "none-detected"
    dirty_files = git_info.get("dirty_files", [])
    dirty_block = "\n".join(f"  - `{item}`" for item in dirty_files) if dirty_files else "  - none"
    gates_block = "\n".join(
        f"- [ ] `[{key}]` {label}" for key, label in STANDARD_GATES.items()
    )

    template = (
        "# Orchestrator State Ledger\n\n"
        f"- **Updated (UTC):** {utc_now()}\n"
        f"- **Objective:** {objective or 'TBD'}\n"
        f"- **Mode:** {project_info.get('mode', 'unknown')}\n"
        f"- **Detected Stack:** {stack_list}\n"
        f"- **Git Branch:** {git_info.get('branch') or 'non-git'}\n\n"
        "## Pre-Existing Dirty Files (Do Not Clobber)\n"
        f"{dirty_block}\n\n"
        "## Skill Phases\n"
        "- **Phase 1 (Spec/Architecture):** [pending]\n"
        "- **Phase 2 (Build/Implement):** [pending]\n"
        "- **Phase 3 (Verify/Security/Ship):** [pending]\n\n"
        "## Locked Decisions & Interfaces\n"
        "- TBD\n\n"
        "## Verification Gates\n"
        f"{gates_block}\n\n"
        "## Phase Handoff Log\n"
        "<!-- Managed via discover_skills.py --log-handoff -->\n"
    )
    atomic_write_text(ledger_path, template)
    if force or not state_json_path(project_dir).is_file():
        save_state_json(project_dir, {"gate_attempts": {}, "circuit_open": [], "gates": {}})
    return {
        "status": "created",
        "ledger_path": str(ledger_path.resolve()),
        "git_exclude_updated": excluded,
    }


def mark_gate(
    project_dir: Path,
    project_info: dict[str, Any],
    gate_key: str,
    status: str,
    evidence: str,
    run_command: str = "",
) -> dict[str, Any]:
    key = gate_key.strip().lower()
    st = status.strip().lower()
    if st not in {"pass", "fail", "skip", "pending"}:
        raise ValueError(f"Unsupported gate status: {status}")

    observed: dict[str, Any] | None = None
    if st in {"pass", "fail"}:
        if not run_command.strip():
            raise ValueError("--run is required with --mark-gate pass|fail so the exit code is observed")
        observed = run_evidence_command(run_command, cwd=project_dir)
        if st == "pass" and int(observed["returncode"]) != 0:
            raise ValueError(
                f"Refusing to record pass: command exited {observed['returncode']}: {run_command}"
            )
        if st == "fail" and int(observed["returncode"]) == 0:
            raise ValueError(f"Refusing to record fail: command exited 0: {run_command}")
        extra = f" (exit {observed['returncode']})"
        evidence = (evidence.strip() + extra).strip() if evidence.strip() else f"{run_command}{extra}"

    init_ledger(project_dir, "", project_info, force=False, reset_circuit=False)
    ledger_path = project_dir / ".agent-state" / "orchestrator.md"
    content = ledger_path.read_text(encoding="utf-8", errors="replace")

    box = "x" if st == "pass" else ("!" if st == "fail" else " ")
    label = STANDARD_GATES.get(key, key)
    ev_suffix = f" -- `{st.upper()}`: {evidence.strip()}" if evidence.strip() else f" -- `{st.upper()}`"
    new_line = f"- [{box}] `[{key}]` {label}{ev_suffix}"

    state = load_state_json(project_dir)
    attempts = int(state["gate_attempts"].get(key, 0) or 0)
    circuit = list(state["circuit_open"])
    if st == "fail":
        attempts += 1
        if attempts >= CIRCUIT_BREAKER_LIMIT and key not in circuit:
            circuit.append(key)
    elif st == "pass":
        attempts = 0
        circuit = [item for item in circuit if item != key]
    state["gate_attempts"][key] = attempts
    state["circuit_open"] = circuit
    state["gates"][key] = {"status": st, "evidence": evidence.strip()}
    save_state_json(project_dir, state)

    pattern = re.compile(rf"^- \[[ xX!]\] `\[{re.escape(key)}\]`.*$", re.MULTILINE)
    if pattern.search(content):
        content = pattern.sub(lambda _: new_line, content, count=1)
    elif "## Verification Gates\n" in content:
        content = content.replace("## Verification Gates\n", f"## Verification Gates\n{new_line}\n", 1)
    else:
        content = content.rstrip() + f"\n\n## Verification Gates\n{new_line}\n"

    content = touch_ledger_timestamp(content)
    atomic_write_text(ledger_path, content)
    result: dict[str, Any] = {
        "status": "updated",
        "gate": key,
        "gate_status": st,
        "attempts": attempts,
        "circuit_open": key in circuit,
        "ledger_path": str(ledger_path.resolve()),
    }
    if observed is not None:
        result["returncode"] = observed["returncode"]
        result["run"] = observed["argv"]
    return result


def log_handoff(
    project_dir: Path,
    project_info: dict[str, Any],
    phase: str,
    files: str,
    interfaces: str,
    commands: str,
    risks: str,
    next_inputs: str,
) -> dict[str, Any]:
    init_ledger(project_dir, "", project_info, force=False, reset_circuit=False)
    ledger_path = project_dir / ".agent-state" / "orchestrator.md"
    content = ledger_path.read_text(encoding="utf-8", errors="replace")

    entry = (
        f"\n### {phase.strip() or 'Phase'} ({utc_now()})\n"
        f"- **Files Touched:** {files.strip() or 'none'}\n"
        f"- **Interfaces & Env Vars Locked:** {interfaces.strip() or 'none'}\n"
        f"- **Commands Run + Exit Codes:** {commands.strip() or 'none'}\n"
        f"- **Active Risks / Known Gaps:** {risks.strip() or 'none'}\n"
        f"- **Next Phase Inputs:** {next_inputs.strip() or 'none'}\n"
    )
    content = touch_ledger_timestamp(content).rstrip() + "\n" + entry
    atomic_write_text(ledger_path, content)
    return {
        "status": "logged",
        "phase": phase.strip() or "Phase",
        "ledger_path": str(ledger_path.resolve()),
    }
