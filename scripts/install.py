#!/usr/bin/env python3
"""Cross-platform zero-dependency installer for skill-orchestrator2."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

SOURCE_ROOT = Path(__file__).resolve().parent.parent
if str(SOURCE_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT / "scripts"))

import discover_skills as ds  # noqa: E402
import grok_jit_catalog as jit  # noqa: E402

SKIP_COPY_DIRS = {".git", ".agent-state", "__pycache__", ".pytest_cache", ".mypy_cache", ".backups"}
SKIP_COPY_FILES = {".DS_Store", "Thumbs.db", "Desktop.ini"}
HOOK_PY_FILES = (
    "inject_load_list.py",
    "enforce_load_list.py",
    "session_start_jit.py",
    "jit_path.py",
)


def collect_deploy_files(root: Path) -> list[str]:
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(str(root), followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_COPY_DIRS)
        for fname in sorted(filenames):
            if fname in SKIP_COPY_FILES or fname.endswith((".pyc", ".pyo")):
                continue
            full = Path(dirpath) / fname
            files.append(full.relative_to(root).as_posix())
    return sorted(files)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def copy_deploy_tree(from_root: Path, to_root: Path, prune_stale: bool = True) -> list[str]:
    files = collect_deploy_files(from_root)
    if prune_stale and to_root.exists():
        wanted = set(files)
        for dirpath, dirnames, filenames in os.walk(str(to_root), followlinks=False):
            dirnames[:] = [d for d in dirnames if d not in {".backups"}]
            for fname in filenames:
                existing = Path(dirpath) / fname
                rel = existing.relative_to(to_root).as_posix()
                if rel not in wanted:
                    existing.unlink()
        for dirpath, dirnames, filenames in os.walk(str(to_root), topdown=False, followlinks=False):
            p = Path(dirpath)
            if p != to_root and p.name != ".backups" and not any(p.iterdir()):
                p.rmdir()

    for rel in files:
        src = from_root / rel
        dst = to_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        if sha256_file(src) != sha256_file(dst):
            raise RuntimeError(f"Hash mismatch after copy: {rel}")
    return files


def resolve_targets(target_arg: str, home: Path) -> list[tuple[str, Path]]:
    mapping = {
        "antigravity": [
            ("antigravity-config", home / ".gemini" / "config" / "skills" / "skill-orchestrator"),
            ("antigravity-shared", home / ".gemini" / "skills" / "skill-orchestrator2"),
        ],
        "grok": [("grok-imported", home / ".grok" / "imported-cli-skills" / "skill-orchestrator2")],
        "claude": [("claude", home / ".claude" / "skills" / "skill-orchestrator2")],
        "codex": [("codex", home / ".codex" / "skills" / "skill-orchestrator2")],
        "cursor": [("cursor", home / ".cursor" / "skills" / "skill-orchestrator2")],
    }
    requested = [t.strip().lower() for t in target_arg.split(",") if t.strip()]
    if "all" in requested:
        requested = ["antigravity", "grok", "claude", "codex", "cursor"]
    out: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for name in requested:
        if name not in mapping:
            raise ValueError(f"Unknown target '{name}'. Choose from: antigravity, grok, claude, codex, cursor, all")
        for label, path in mapping[name]:
            if path not in seen:
                seen.add(path)
                out.append((label, path))
    return out


def backup_and_remove_dir(target: Path, backup_root: Path, label: str) -> Path:
    backup_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = backup_root / f"{label}-{stamp}"
    shutil.copytree(target, dest)
    shutil.rmtree(target)
    return dest


def wire_global_agents(agents_path: Path, template_path: Path) -> str:
    hook_text = template_path.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
    existing = agents_path.read_text(encoding="utf-8") if agents_path.is_file() else ""
    pattern = re.compile(r"(?s)<!-- BEGIN skill-orchestrator -->.*?<!-- END skill-orchestrator -->")
    if pattern.search(existing):
        updated = pattern.sub(hook_text, existing)
        action = "updated"
    else:
        sep = "\n\n" if existing and not existing.endswith("\n") else ("\n" if existing else "")
        updated = f"{existing}{sep}{hook_text}\n"
        action = "appended"
    ds.atomic_write_text(agents_path, updated)
    return action


def compare_trees(source: Path, dest: Path) -> dict[str, Any]:
    wanted = collect_deploy_files(source)
    dest_files = collect_deploy_files(dest) if dest.is_dir() else []
    wanted_set = set(wanted)
    dest_set = set(dest_files)
    missing = sorted(wanted_set - dest_set)
    extra = sorted(dest_set - wanted_set)
    mismatched: list[str] = []
    for rel in wanted:
        src = source / rel
        dst = dest / rel
        if src.is_file() and dst.is_file() and sha256_file(src) != sha256_file(dst):
            mismatched.append(rel)
    return {
        "missing": missing,
        "extra": extra,
        "mismatched": mismatched,
        "ok": dest.is_dir() and not missing and not mismatched,
    }


def compare_hooks(source: Path, home: Path) -> dict[str, Any]:
    hooks_src = source / "hooks"
    hooks_dst = home / ".grok" / "hooks"
    missing: list[str] = []
    mismatched: list[str] = []
    present = hooks_dst.is_dir()
    for name in HOOK_PY_FILES:
        src = hooks_src / name
        dst = hooks_dst / name
        if not dst.is_file():
            missing.append(name)
        elif src.is_file() and sha256_file(src) != sha256_file(dst):
            mismatched.append(name)
    return {
        "present": present,
        "missing": missing,
        "mismatched": mismatched,
        "ok": present and not missing and not mismatched,
    }


def unselected_existing_dests(target_arg: str, home: Path) -> list[dict[str, str]]:
    selected = {p.resolve() for _, p in resolve_targets(target_arg, home)}
    skipped: list[dict[str, str]] = []
    for label, path in resolve_targets("all", home):
        if path.resolve() in selected:
            continue
        if (path / "SKILL.md").is_file():
            skipped.append(
                {
                    "label": label,
                    "path": str(path),
                    "warning": "exists but skipped by --target",
                }
            )
    return skipped


def verify_install(target_arg: str, home: Path, source: Path | None = None) -> dict[str, Any]:
    src = source or SOURCE_ROOT
    dests: list[dict[str, Any]] = []
    all_ok = True
    grok_selected = False
    for label, dest in resolve_targets(target_arg, home):
        if label == "grok-imported":
            grok_selected = True
        cmp = compare_trees(src, dest)
        cmp["label"] = label
        cmp["path"] = str(dest)
        dests.append(cmp)
        if not cmp["ok"]:
            all_ok = False
    hooks = compare_hooks(src, home)
    if grok_selected or hooks["present"]:
        if not hooks["ok"]:
            all_ok = False
    skipped = unselected_existing_dests(target_arg, home)
    return {
        "status": "ok" if all_ok else "drift",
        "ok": all_ok,
        "dests": dests,
        "hooks": hooks,
        "skipped": skipped,
    }


def rollback_target(target: Path, backup_root: Path, dry_run: bool) -> dict[str, str]:
    if not backup_root.is_dir():
        raise FileNotFoundError(f"No backup directory found at {backup_root}")
    candidates = sorted(
        [d for d in backup_root.iterdir() if d.is_dir() and d.name.startswith("skill-orchestrator-")],
        key=lambda d: d.name,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(f"No skill-orchestrator backups found in {backup_root}")
    latest = candidates[0]
    if not dry_run:
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(latest, target)
    return {"status": "dry-run" if dry_run else "rolled-back", "backup": str(latest), "target": str(target)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-platform installer for skill-orchestrator2.")
    parser.add_argument("--target", default="antigravity,grok", help="antigravity, grok, claude, codex, cursor, or all")
    parser.add_argument("--home", default=str(Path.home()), help="Override home directory (for testing).")
    parser.add_argument("--dry-run", action="store_true", help="Stage, test, and verify hashes without editing targets.")
    parser.add_argument("--skip-tests", action="store_true", help="Skip unit tests before install.")
    parser.add_argument(
        "--rollback",
        action="store_true",
        help="Restore the latest backup for each --target destination.",
    )
    parser.add_argument("--wire-global-agents", action="store_true", help="Inject policy block into ~/.gemini/AGENTS.md.")
    parser.add_argument("--grok-jit-proof", action="store_true", help="Install Grok JIT hooks & disabled list JSON.")
    parser.add_argument("--write-grok-config", action="store_true", help="Merge skills.disabled into ~/.grok/config.toml.")
    parser.add_argument("--remove-legacy-orchestrator", action="store_true", help="Back up and remove legacy V1 skill-orchestrator collisions.")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="SHA-256 compare --target dests (and Grok hooks) to this checkout; do not install.",
    )
    args = parser.parse_args()

    home = Path(args.home).resolve()

    if args.verify:
        report = verify_install(args.target, home)
        print(json.dumps(report, indent=2))
        return 0 if report.get("ok") else 1

    if args.rollback:
        results: list[dict[str, str]] = []
        restored = 0
        for label, dest in resolve_targets(args.target, home):
            broot = dest.parent / ".backups"
            try:
                item = rollback_target(dest, broot, args.dry_run)
                item["label"] = label
                results.append(item)
                if item.get("status") in {"rolled-back", "dry-run"}:
                    restored += 1
            except FileNotFoundError as exc:
                results.append(
                    {"label": label, "status": "skipped", "target": str(dest), "reason": str(exc)}
                )
        print(json.dumps({"status": "rollback", "results": results}, indent=2))
        return 0 if restored else 1

    targets = resolve_targets(args.target, home)
    with tempfile.TemporaryDirectory(prefix="skill-orchestrator2-stage-") as stage_tmp:
        stage_dir = Path(stage_tmp)
        staged_files = copy_deploy_tree(SOURCE_ROOT, stage_dir, prune_stale=False)

        if not args.skip_tests:
            test_proc = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", str(stage_dir / "tests"), "-q"],
                cwd=str(stage_dir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if test_proc.returncode != 0:
                sys.stderr.write(test_proc.stdout + "\n" + test_proc.stderr)
                return test_proc.returncode

        if args.dry_run:
            print(
                json.dumps(
                    {
                        "status": "dry-run",
                        "staged_files": len(staged_files),
                        "targets": [{"label": lbl, "path": str(p)} for lbl, p in targets],
                    },
                    indent=2,
                )
            )
            return 0

        installed: list[dict[str, str]] = []
        for label, dest in targets:
            if dest.exists():
                broot = dest.parent / ".backups"
                broot.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                shutil.copytree(dest, broot / f"skill-orchestrator-{stamp}")
            copy_deploy_tree(stage_dir, dest, prune_stale=True)
            installed.append({"label": label, "path": str(dest)})

        removed_legacy: list[dict[str, str]] = []
        if args.remove_legacy_orchestrator:
            for legacy_dir, backup_parent in (
                (home / ".grok" / "imported-cli-skills" / "skill-orchestrator", home / ".grok" / "imported-cli-skills" / ".backups"),
                (home / ".gemini" / "skills" / "skill-orchestrator", home / ".gemini" / "skills" / ".backups"),
            ):
                if legacy_dir.is_dir() and (legacy_dir / "SKILL.md").is_file():
                    text = (legacy_dir / "SKILL.md").read_text(encoding="utf-8", errors="replace").lower()
                    has_v3 = (legacy_dir / "scripts" / "discover_skills.py").is_file()
                    if any(m in text for m in jit.LEGACY_MARKERS) or not has_v3:
                        bdest = backup_and_remove_dir(legacy_dir, backup_parent, "skill-orchestrator-v1")
                        removed_legacy.append({"removed": str(legacy_dir), "backup": str(bdest)})

        jit_info: dict[str, str] = {}
        if args.grok_jit_proof:
            hooks_dir = home / ".grok" / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)
            for hname in HOOK_PY_FILES:
                shutil.copy2(stage_dir / "hooks" / hname, hooks_dir / hname)
            hook_json = hooks_dir / "skill-orchestrator-jit.json"
            jit.write_grok_hook_json(hook_json, [sys.executable], hooks_dir)
            disabled_out = home / ".grok" / "skill-orchestrator-jit-disabled.json"
            names = jit.disabled_names(home, include_bundled=False)
            jit.write_disabled(disabled_out, names)
            jit_info = {"hook_json": str(hook_json), "disabled_json": str(disabled_out), "disabled_count": str(len(names))}
            if args.write_grok_config:
                cfg = home / ".grok" / "config.toml"
                if cfg.is_file():
                    shutil.copy2(cfg, str(cfg) + ".bak-jit")
                existing_cfg = cfg.read_text(encoding="utf-8") if cfg.is_file() else ""
                ds.atomic_write_text(cfg, jit.merge_disabled_into_toml(existing_cfg, names))
                jit_info["config_toml"] = str(cfg)

        agents_status = ""
        if args.wire_global_agents:
            agents_status = wire_global_agents(home / ".gemini" / "AGENTS.md", stage_dir / "templates" / "AGENTS.global.md")

        smoke_target = installed[0]["path"]
        smoke = subprocess.run(
            [sys.executable, str(Path(smoke_target) / "scripts" / "discover_skills.py"), "--project", str(Path.cwd()), "--home-override", str(home), "--task", "diagnostic check", "--compact"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if smoke.returncode != 0:
            sys.stderr.write(smoke.stderr)
            return smoke.returncode

        skipped = unselected_existing_dests(args.target, home)
        print(
            json.dumps(
                {
                    "status": "installed",
                    "installed": installed,
                    "removed_legacy": removed_legacy,
                    "grok_jit": jit_info,
                    "global_agents": agents_status,
                    "skipped": skipped,
                },
                indent=2,
            )
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
