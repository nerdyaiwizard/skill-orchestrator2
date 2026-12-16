#!/usr/bin/env python3
"""Build a Grok [skills] disabled list, enforce closed load lists, and prove sessions."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import discover_skills as ds  # noqa: E402

KEEP_NAMES = {ds.canonical_skill_name(n) for n in ds.SELF_SKILL_NAMES}
READ_TOOLS = {"read_file", "Read", "read"}
LEGACY_MARKERS = ("deepcoder", "10x customer value")
MAX_CTX = 9000
STATE_ENV = "SKILL_ORCHESTRATOR_JIT_STATE"
SESSION_ENVS = (
    "SKILL_ORCHESTRATOR_JIT_SESSION",
    "GROK_SESSION_ID",
    "CLAUDE_SESSION_ID",
    "TERM_SESSION_ID",
)
PRETOOL_MATCHER = "read_file|Read|read|grep|Grep|glob|Glob|run_terminal_command|Bash"
SKILL_MD_REF_RE = re.compile(r"""([^\s"'`|;&<>()]+[/\\]skill\.md|skill\.md)""", re.IGNORECASE)
HARNESS_MARKERS = (".claude", ".gemini", ".grok", ".codex", ".cursor", ".agent", ".agents")


def _norm_skill_path(raw: str) -> str:
    cleaned = raw.strip().strip("\"'")
    if not cleaned:
        return ""
    try:
        p = Path(cleaned)
        if p.exists():
            return os.path.normcase(os.path.realpath(str(p))).replace("\\", "/")
    except OSError:
        pass
    norm = cleaned.replace("\\", "/")
    while "//" in norm:
        norm = norm.replace("//", "/")
    return norm.rstrip("/").lower()


def iter_skill_names(home: Path, include_bundled: bool) -> list[str]:
    names: set[str] = set()
    roots = [home / ".grok" / "imported-cli-skills"]
    if include_bundled:
        roots.append(home / ".grok" / "bundled" / "skills")
    for root in roots:
        if not root.is_dir():
            continue
        for skill_md in ds.walk_skill_files(root, allowed_roots=[home]):
            try:
                raw = skill_md.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            meta = ds.parse_frontmatter(raw)
            name = str(meta.get("name") or skill_md.parent.name).strip()
            if name:
                names.add(name)
    return sorted(names)


def disabled_names(home: Path, include_bundled: bool) -> list[str]:
    out = []
    for name in iter_skill_names(home, include_bundled=include_bundled):
        if ds.canonical_skill_name(name) in KEEP_NAMES:
            continue
        out.append(name)
    return out


def write_disabled(path: Path, names: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "skills": {"disabled": names},
        "count": len(names),
        "keep": sorted(KEEP_NAMES),
    }
    ds.atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def _session_id() -> str:
    for key in SESSION_ENVS:
        val = os.environ.get(key, "").strip()
        if val:
            return re.sub(r"[^A-Za-z0-9._-]+", "_", val)[:80]
    return ""


def resolve_project_dir(cwd: str | Path | None) -> str:
    """Use the git repo root for --project when cwd is a workspace or subdirectory."""
    raw = Path(str(cwd)) if cwd else Path.cwd()
    start = raw if raw.is_dir() else Path.cwd()
    try:
        start = start.resolve()
    except OSError:
        start = Path.cwd()
    if start.parent == start:
        return str(start)
    info = ds.resolve_git_paths(start)
    root = info.get("repo_root")
    if not root:
        return str(start)
    repo = Path(str(root))
    try:
        repo = repo.resolve()
    except OSError:
        return str(start)
    if repo.parent == repo or not repo.is_dir():
        return str(start)
    return str(repo)


def state_path() -> Path:
    override = os.environ.get(STATE_ENV, "").strip()
    if override:
        return Path(override)
    grok = Path.home() / ".grok"
    sid = _session_id()
    if sid:
        return grok / f"skill-orchestrator-jit-state-{sid}.json"
    return grok / "skill-orchestrator-jit-state.json"


def orchestrator_skill_roots() -> list[Path]:
    roots: list[Path] = [ROOT]
    env = os.environ.get("SKILL_ORCHESTRATOR_ROOT", "").strip()
    if env:
        roots.append(Path(env))
    home = Path.home()
    roots.extend(
        [
            home / ".grok" / "imported-cli-skills" / "skill-orchestrator2",
            home / ".grok" / "imported-cli-skills" / "skill-orchestrator",
            home / ".gemini" / "skills" / "skill-orchestrator2",
            home / ".gemini" / "config" / "skills" / "skill-orchestrator",
            home / ".claude" / "skills" / "skill-orchestrator2",
            home / ".codex" / "skills" / "skill-orchestrator2",
            home / ".cursor" / "skills" / "skill-orchestrator2",
        ]
    )
    return roots


def write_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(state)
    payload.setdefault("ts", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    ds.atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def load_state(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"paths": [], "gap": True, "hint": "Write a 5-line micro-spec and continue."}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"paths": [], "gap": True, "hint": "Write a 5-line micro-spec and continue."}
    return data if isinstance(data, dict) else {"paths": []}


def detect_legacy_orchestrator(imported_root: Path) -> dict[str, Any]:
    sibling = imported_root / "skill-orchestrator"
    v3 = imported_root / "skill-orchestrator2"
    empty = {"collision": False, "reason": "", "path": ""}
    if not sibling.is_dir() or not (sibling / "SKILL.md").is_file():
        return empty
    try:
        text = (sibling / "SKILL.md").read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return empty
    has_v3 = (sibling / "scripts" / "discover_skills.py").is_file()
    if any(marker in text for marker in LEGACY_MARKERS) or not has_v3:
        return {"collision": True, "reason": "legacy_v1", "path": str(sibling)}
    if v3.is_dir() and (v3 / "SKILL.md").is_file():
        return {"collision": True, "reason": "duplicate_v3", "path": str(sibling)}
    return empty


def collect_skill_md_reads(session_dir: Path) -> list[str]:
    found: list[str] = []
    files = list(session_dir.glob("*.jsonl")) + list(session_dir.glob("*.json"))
    for path in files:
        if path.name.endswith(".lock"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "skill.md" not in text.lower():
            continue
        for line in text.splitlines():
            if "skill.md" not in line.lower():
                continue
            try:
                obj: Any = json.loads(line)
            except json.JSONDecodeError:
                if "skill.md" in line.lower() and any(t.lower() in line.lower() for t in READ_TOOLS):
                    found.append(line.strip()[:500])
                continue
            blob = json.dumps(obj, ensure_ascii=False)
            if "skill.md" not in blob.lower():
                continue
            args = obj.get("arguments") or obj.get("input") or obj.get("tool_input") or obj.get("toolInput") or {}
            target = ""
            if isinstance(args, dict):
                target = str(args.get("target_file") or args.get("path") or args.get("file") or "")
            if not target:
                for key in ("target_file", "path", "file"):
                    if key in obj:
                        target = str(obj[key])
                        break
            if target.lower().endswith("skill.md"):
                found.append(target)
            elif any(t.lower() in blob.lower() for t in READ_TOOLS) and "skill.md" in blob.lower():
                found.append(target or blob[:300])
    return found


def allowed_from_load_list(load_list: dict[str, Any]) -> set[str]:
    allowed: set[str] = set()
    for item in load_list.get("paths") or []:
        raw = str(item.get("skill_md") or "")
        if not raw:
            continue
        norm = _norm_skill_path(raw)
        if norm:
            allowed.add(norm)
    return allowed


def is_orchestrator_path(target: str) -> bool:
    """True for this package's SKILL.md, including installer staging copies."""
    if not target:
        return False
    try:
        resolved = Path(target).resolve()
    except OSError:
        return False
    if resolved.name.lower() != "skill.md":
        return False
    parent = resolved.parent
    if not (parent / "scripts" / "grok_jit_catalog.py").is_file():
        return False
    try:
        if parent.resolve() == ROOT.resolve():
            return True
    except OSError:
        pass
    return parent.name.lower() in {"skill-orchestrator", "skill-orchestrator2"}


def _leaf_canonical(name: str) -> str:
    raw = str(name or "").strip().lower().replace("_", "-")
    if ":" in raw:
        raw = raw.split(":")[-1]
    return raw


def _harness_home(path: Path) -> Path | None:
    try:
        resolved = path.resolve()
    except OSError:
        return None
    markers = {item.lower() for item in HARNESS_MARKERS}
    parts = resolved.parts
    for i, part in enumerate(parts):
        if part.lower() in markers and i > 0:
            return Path(*parts[:i])
    return None


def _listed_canonicals(load_list: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    for item in load_list.get("paths") or []:
        for raw in (item.get("canonical"), item.get("name")):
            key = _leaf_canonical(str(raw or ""))
            if key:
                keys.add(key)
        skill_md = str(item.get("skill_md") or "")
        if skill_md:
            keys.add(_leaf_canonical(Path(skill_md).parent.name))
    keys.discard("")
    return keys


def is_harness_alias_skill_md(target: str, load_list: dict[str, Any]) -> bool:
    """Allow another harness copy of a listed skill (Gemini vs Claude plugin cache)."""
    if not target.replace("\\", "/").lower().endswith("skill.md"):
        return False
    try:
        resolved = Path(target).resolve()
    except OSError:
        return False
    if resolved.name.lower() != "skill.md":
        return False
    target_home = _harness_home(resolved)
    if target_home is None:
        return False
    target_key = _leaf_canonical(resolved.parent.name)
    if target_key not in _listed_canonicals(load_list):
        return False
    try:
        target_home_res = target_home.resolve()
    except OSError:
        return False
    for item in load_list.get("paths") or []:
        raw = str(item.get("skill_md") or "")
        if not raw:
            continue
        listed_home = _harness_home(Path(raw))
        if listed_home is None:
            continue
        try:
            if listed_home.resolve() != target_home_res:
                continue
        except OSError:
            continue
        listed_key = _leaf_canonical(item.get("canonical") or item.get("name") or Path(raw).parent.name)
        if listed_key == target_key:
            return True
    return False


def is_allowed_skill_md(target: str, load_list: dict[str, Any]) -> bool:
    if not target:
        return True
    if not target.replace("\\", "/").lower().endswith("skill.md"):
        return True
    if is_orchestrator_path(target):
        return True
    allowed = allowed_from_load_list(load_list)
    norm_target = _norm_skill_path(target)
    if norm_target and norm_target in allowed:
        return True
    return is_harness_alias_skill_md(target, load_list)


def _deny_reason(ref: str, state: dict[str, Any]) -> str:
    names = [
        str(item.get("name") or item.get("canonical") or "").strip()
        for item in (state.get("paths") or [])
    ]
    allowed = ", ".join(name for name in names if name) or "(none)"
    return f"off-list SKILL.md; obey JIT load list. blocked={ref} allowed={allowed}"


def prove(session_dir: Path, load_list: dict[str, Any]) -> dict[str, Any]:
    reads = collect_skill_md_reads(session_dir)
    allowed = allowed_from_load_list(load_list)
    offenders: list[str] = []
    for item in reads:
        if not is_allowed_skill_md(item, load_list):
            offenders.append(item)
    return {
        "ok": len(offenders) == 0,
        "reads": reads,
        "offenders": offenders,
        "allowed": sorted(allowed),
    }


def format_load_list_text(state: dict[str, Any]) -> str:
    paths = state.get("paths") or []
    if state.get("gap") and not paths:
        hint = str(state.get("hint") or "Write a 5-line micro-spec and continue.")
        return f"JIT load list (schema 5). {hint}"[:MAX_CTX]
    lines = ["JIT load list (schema 5). Read only these SKILL.md files this turn:"]
    for item in paths:
        lines.append(f"- {item.get('skill_md') or item.get('name')}")
    lines.append("Do not Read other SKILL.md files this turn.")
    return "\n".join(lines)[:MAX_CTX]


def apply_sticky(previous: dict[str, Any], listing: dict[str, Any], cwd: str) -> dict[str, Any]:
    if not listing.get("gap"):
        return listing
    prev_paths = previous.get("paths") or []
    if not prev_paths:
        return listing
    if str(previous.get("cwd") or "") != str(cwd):
        return listing
    out = dict(listing)
    out["gap"] = False
    out["hint"] = None
    out["paths"] = list(prev_paths)
    return out


def session_start_payload() -> dict[str, str]:
    return {
        "systemMessage": (
            "Imported catalog skills are [disabled]. Run skill-orchestrator2 "
            "discover_skills.py --load-list-json. Read only paths[].skill_md "
            "files plus this orchestrator. Do not pick skills from a dumped catalog."
        )
    }


def _event_tool(event: dict[str, Any]) -> str:
    return str(event.get("tool_name") or event.get("toolName") or event.get("tool") or "")


def _event_input(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("tool_input") or event.get("toolInput") or event.get("input") or {}
    return raw if isinstance(raw, dict) else {}


def _event_target(event: dict[str, Any]) -> str:
    inp = _event_input(event)
    return str(
        inp.get("target_file")
        or inp.get("file_path")
        or inp.get("path")
        or inp.get("file")
        or event.get("resolvedPath")
        or event.get("resolved_path")
        or ""
    )


def _extract_skill_md_refs(event: dict[str, Any]) -> list[str]:
    refs: list[str] = []
    target = _event_target(event)
    if target and target.replace("\\", "/").lower().endswith("skill.md"):
        refs.append(target)
    inp = _event_input(event)
    for key in ("command", "cmd", "CommandLine", "glob", "pattern", "query"):
        val = inp.get(key)
        if isinstance(val, str) and "skill.md" in val.lower():
            for match in SKILL_MD_REF_RE.findall(val):
                refs.append(match)
    return refs


def enforce_pretool(event: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    ctx = format_load_list_text(state)
    payload: dict[str, Any] = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": ctx,
        }
    }
    for ref in _extract_skill_md_refs(event):
        if not is_allowed_skill_md(ref, state):
            payload["decision"] = "deny"
            payload["reason"] = _deny_reason(ref, state)
            return payload
    return payload


def merge_disabled_into_toml(text: str, names: list[str]) -> str:
    formatted = ", ".join(json.dumps(n, ensure_ascii=False) for n in names)
    assignment = f"disabled = [{formatted}]"
    header = re.search(r"(?m)^\[skills\][^\n]*\n", text)
    if not header:
        body = text.rstrip()
        sep = "\n\n" if body else ""
        return f"{body}{sep}[skills]\n{assignment}\n"
    start = header.end()
    rest = text[start:]
    next_table = re.search(r"(?m)^\[[^\]]+\]", rest)
    section = rest[: next_table.start()] if next_table else rest
    after = rest[next_table.start() :] if next_table else ""
    if re.search(r"(?m)^disabled\s*=", section):
        section = re.sub(r"(?m)^disabled\s*=\s*\[[\s\S]*?\]", assignment, section, count=1)
    else:
        section = assignment + "\n" + section
    return text[:start] + section + after


def toml_disabled_snippet(names: list[str]) -> str:
    formatted = ", ".join(json.dumps(n, ensure_ascii=False) for n in names)
    return f"[skills]\ndisabled = [{formatted}]\n"


def _cmd_line(parts: list[str]) -> str:
    quoted = []
    for part in parts:
        if any(ch in part for ch in (' ', '\\', '"')):
            quoted.append('"' + part.replace('"', '\\"') + '"')
        else:
            quoted.append(part)
    return " ".join(quoted)


def grok_hook_payload(python_cmd: list[str], hooks_dir: Path) -> dict[str, Any]:
    bits = [str(p) for p in python_cmd]

    def cmd(name: str) -> str:
        return _cmd_line(bits + [str(hooks_dir / name)])

    return {
        "hooks": {
            "SessionStart": [{"hooks": [{"type": "command", "command": cmd("session_start_jit.py")}]}],
            "UserPromptSubmit": [
                {"hooks": [{"type": "command", "command": cmd("inject_load_list.py"), "timeout": 30}]}
            ],
            "PreToolUse": [
                {
                    "matcher": PRETOOL_MATCHER,
                    "hooks": [{"type": "command", "command": cmd("enforce_load_list.py")}],
                }
            ],
        }
    }


def write_grok_hook_json(path: Path, python_cmd: list[str], hooks_dir: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.atomic_write_text(path, json.dumps(grok_hook_payload(python_cmd, hooks_dir), indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Grok JIT catalog disable list and session proof.")
    parser.add_argument("--home", default=str(Path.home()))
    parser.add_argument("--write-disabled", default="", help="Write JSON {skills.disabled:[...]} to this path.")
    parser.add_argument("--include-bundled", action="store_true")
    parser.add_argument("--prove", default="", help="Session directory to scan.")
    parser.add_argument("--load-list", default="", help="JSON file from discover --load-list-json.")
    parser.add_argument("--detect-legacy", default="", help="Imported-cli-skills directory to scan for v1 collision.")
    parser.add_argument("--merge-config", default="", help="config.toml path to merge skills.disabled into.")
    parser.add_argument("--disabled-json", default="", help="JSON from --write-disabled, used with --merge-config.")
    parser.add_argument("--write-hook-json", default="", help="Write Grok hooks JSON to this path.")
    parser.add_argument("--hooks-dir", default="", help="Directory of hook scripts for --write-hook-json.")
    parser.add_argument("--python-cmd", default="python", help="Python executable for hook command lines.")
    args = parser.parse_args()
    home = Path(args.home)

    if args.detect_legacy:
        result = detect_legacy_orchestrator(Path(args.detect_legacy))
        print(json.dumps(result, ensure_ascii=False))
        return 0

    if args.merge_config:
        dest = Path(args.merge_config)
        names: list[str] = []
        if args.disabled_json:
            blob = json.loads(Path(args.disabled_json).read_text(encoding="utf-8"))
            names = list((blob.get("skills") or {}).get("disabled") or blob.get("disabled") or [])
        else:
            names = disabled_names(home, include_bundled=args.include_bundled)
        existing = dest.read_text(encoding="utf-8") if dest.is_file() else ""
        dest.parent.mkdir(parents=True, exist_ok=True)
        ds.atomic_write_text(dest, merge_disabled_into_toml(existing, names))
        print(json.dumps({"status": "merged", "path": str(dest.resolve()), "count": len(names)}, ensure_ascii=False))
        return 0

    if args.write_hook_json:
        hooks_dir = Path(args.hooks_dir) if args.hooks_dir else Path(args.write_hook_json).resolve().parent
        py_cmd = [part for part in args.python_cmd.split(" ") if part]
        dest = Path(args.write_hook_json)
        write_grok_hook_json(dest, py_cmd, hooks_dir)
        print(json.dumps({"status": "wrote", "path": str(dest.resolve())}, ensure_ascii=False))
        return 0

    if args.write_disabled:
        names = disabled_names(home, include_bundled=args.include_bundled)
        dest = Path(args.write_disabled)
        write_disabled(dest, names)
        print(json.dumps({"status": "wrote", "path": str(dest.resolve()), "count": len(names)}, ensure_ascii=False))
        return 0

    if args.prove:
        session = Path(args.prove)
        if not session.is_dir():
            print(json.dumps({"error": f"session dir not found: {session}"}), file=sys.stderr)
            return 2
        load_list: dict[str, Any] = {"paths": []}
        if args.load_list:
            load_list = json.loads(Path(args.load_list).read_text(encoding="utf-8"))
        result = prove(session, load_list)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result["ok"] else 1

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
