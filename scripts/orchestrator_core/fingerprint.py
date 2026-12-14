"""Project fingerprinting, manifest parsing, git resolution, and MCP config probing."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

try:
    import tomllib  # type: ignore[import-not-found]
except ImportError:
    tomllib = None

from .constants import (
    CLI_PROBES,
    FASTAPI_IMPORT_RE,
    GO_DEP_MAP,
    NODE_DEP_MAP,
    PYTHON_DEP_MAP,
    SKIP_SCAN_DIRS,
    STACK_MARKERS,
    UNGITTED_PARENT_LIMIT,
)
from .security import safe_relpath


def normalize_py_pkg(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def extract_req_pkg_name(spec: str) -> str | None:
    match = re.match(r"^\s*([A-Za-z0-9_.-]+)", spec)
    if not match:
        return None
    return normalize_py_pkg(match.group(1))


def parse_package_json_deps(path: Path) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(data, dict):
        return set()
    pkgs: set[str] = set()
    for section in ("dependencies", "devDependencies", "peerDependencies"):
        block = data.get(section)
        if isinstance(block, dict):
            pkgs.update(str(k).strip().lower() for k in block.keys())
    return pkgs


def parse_requirements_deps(path: Path) -> set[str]:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    pkgs: set[str] = set()
    for line in raw.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped or stripped.startswith("-"):
            continue
        pkg = extract_req_pkg_name(stripped)
        if pkg:
            pkgs.add(pkg)
    return pkgs


def _parse_pyproject_deps_regex(raw: str) -> set[str]:
    """Non-greedy fallback pyproject.toml dependency extractor for Python 3.9-3.10."""
    pkgs: set[str] = set()
    pattern = re.compile(
        r"""["']([A-Za-z0-9_.-]+)(?:\[[^\]"'\r\n]+\])?(?:\s*(?:==|>=|<=|~=|!=|>|<|@)[^"'\r\n]*)?["']"""
    )
    for quoted in pattern.findall(raw):
        norm = normalize_py_pkg(quoted)
        if norm in PYTHON_DEP_MAP:
            pkgs.add(norm)

    in_poetry_deps = False
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            lower = stripped.lower()
            in_poetry_deps = (
                lower in {"[tool.poetry.dependencies]", "[tool.poetry.dev-dependencies]"}
                or bool(re.match(r"^\[tool\.poetry\.group\.[^]]+\.dependencies\]$", lower))
            )
            continue
        if in_poetry_deps and "=" in stripped and not stripped.startswith("#"):
            key = normalize_py_pkg(stripped.split("=", 1)[0])
            if key in PYTHON_DEP_MAP:
                pkgs.add(key)
    return pkgs


def parse_pyproject_deps(path: Path) -> set[str]:
    """Extract Python dependencies using stdlib tomllib on Python 3.11+ with regex fallback."""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()

    if tomllib is not None:
        try:
            doc = tomllib.loads(raw)
        except Exception:
            return _parse_pyproject_deps_regex(raw)

        pkgs: set[str] = set()

        def ingest_list(items: Any) -> None:
            if not isinstance(items, list):
                return
            for item in items:
                if isinstance(item, str):
                    pkg = extract_req_pkg_name(item)
                    if pkg and pkg in PYTHON_DEP_MAP:
                        pkgs.add(pkg)

        project = doc.get("project")
        if isinstance(project, dict):
            ingest_list(project.get("dependencies"))
            opt_deps = project.get("optional-dependencies")
            if isinstance(opt_deps, dict):
                for group_items in opt_deps.values():
                    ingest_list(group_items)

        dep_groups = doc.get("dependency-groups")
        if isinstance(dep_groups, dict):
            for group_items in dep_groups.values():
                ingest_list(group_items)

        tool = doc.get("tool")
        poetry = tool.get("poetry") if isinstance(tool, dict) else None
        if isinstance(poetry, dict):
            for key_name in ("dependencies", "dev-dependencies"):
                block = poetry.get(key_name)
                if isinstance(block, dict):
                    for k in block.keys():
                        norm = normalize_py_pkg(str(k))
                        if norm in PYTHON_DEP_MAP:
                            pkgs.add(norm)
            groups = poetry.get("group")
            if isinstance(groups, dict):
                for grp in groups.values():
                    if isinstance(grp, dict) and isinstance(grp.get("dependencies"), dict):
                        for k in grp["dependencies"].keys():
                            norm = normalize_py_pkg(str(k))
                            if norm in PYTHON_DEP_MAP:
                                pkgs.add(norm)

        return pkgs

    return _parse_pyproject_deps_regex(raw)


def parse_go_mod_deps(path: Path) -> set[str]:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    mods: set[str] = set()
    for line in raw.splitlines():
        cleaned = line.split("//", 1)[0].strip()
        if not cleaned or cleaned.startswith(("module ", "go ", "toolchain ", "replace ", "exclude ", ")")):
            continue
        if cleaned.startswith("require "):
            cleaned = cleaned[len("require "):].strip()
        if cleaned == "(":
            continue
        parts = cleaned.split()
        if parts and "." in parts[0] and "/" in parts[0]:
            mods.add(parts[0].lower())
    return mods


def add_stack_hit(detected: dict[str, list[str]], stack: str, hit: str) -> None:
    bucket = detected.setdefault(stack, [])
    if hit not in bucket and len(bucket) < 8:
        bucket.append(hit)


def inspect_manifest_file(path: Path, rel_path: str, detected: dict[str, list[str]]) -> None:
    fname = path.name.lower()
    if fname == "package.json":
        for pkg in parse_package_json_deps(path):
            mapped = NODE_DEP_MAP.get(pkg)
            if mapped:
                add_stack_hit(detected, mapped, f"{rel_path}:{pkg}")
    elif fname == "pyproject.toml":
        for pkg in parse_pyproject_deps(path):
            mapped = PYTHON_DEP_MAP.get(pkg)
            if mapped:
                add_stack_hit(detected, mapped, f"{rel_path}:{pkg}")
    elif fname == "requirements.txt" or (fname.startswith("requirements") and fname.endswith(".txt")):
        add_stack_hit(detected, "python", rel_path)
        for pkg in parse_requirements_deps(path):
            mapped = PYTHON_DEP_MAP.get(pkg)
            if mapped:
                add_stack_hit(detected, mapped, f"{rel_path}:{pkg}")
    elif fname == "go.mod":
        for mod in parse_go_mod_deps(path):
            for prefix, mapped in GO_DEP_MAP.items():
                if mod == prefix or mod.startswith(prefix + "/"):
                    add_stack_hit(detected, mapped, f"{rel_path}:{prefix}")
    elif fname in {"main.py", "app.py", "api.py"}:
        try:
            sample = path.read_text(encoding="utf-8", errors="ignore")[:4000]
        except OSError:
            sample = ""
        if FASTAPI_IMPORT_RE.search(sample):
            add_stack_hit(detected, "fastapi", rel_path)


def iter_workspace_ancestors(
    project_dir: Path,
    repo_root: Path | None,
    home_dir: Path | None = None,
    max_ungitted_parents: int = UNGITTED_PARENT_LIMIT,
) -> list[tuple[str, Path]]:
    """Return workspace directories from closest (project_dir) up through intermediate dirs to repo_root."""
    del home_dir
    proj_resolved = project_dir.resolve()
    result: list[tuple[str, Path]] = [("workspace", proj_resolved)]
    if repo_root is not None:
        root_resolved = repo_root.resolve()
        if root_resolved == proj_resolved:
            return result
        try:
            proj_resolved.relative_to(root_resolved)
        except ValueError:
            result.append(("workspace-repo-root", root_resolved))
            return result
        cur = proj_resolved.parent
        while cur != root_resolved and cur != cur.parent:
            result.append(("workspace-intermediate", cur))
            cur = cur.parent
        result.append(("workspace-repo-root", root_resolved))
        return result

    cur = proj_resolved.parent
    steps = 0
    while steps < max_ungitted_parents and cur != cur.parent:
        result.append(("workspace-intermediate", cur))
        if (cur / ".git").exists():
            break
        cur = cur.parent
        steps += 1
    return result


def resolve_git_paths(project_dir: Path) -> dict[str, Any]:
    """Resolve repo root and git common dir across normal repos, subdirs, and git worktrees."""

    def run_git(args: list[str]) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(project_dir),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=3,
                check=False,
            )
            return proc.stdout if proc.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    toplevel_out = run_git(["rev-parse", "--show-toplevel"])
    common_out = run_git(["rev-parse", "--git-common-dir"])
    if toplevel_out and common_out:
        repo_root = Path(toplevel_out.strip()).resolve()
        raw_common = Path(common_out.strip())
        git_common_dir = raw_common.resolve() if raw_common.is_absolute() else (project_dir / raw_common).resolve()
        is_worktree = (repo_root / ".git").is_file()
        branch = (run_git(["rev-parse", "--abbrev-ref", "HEAD"]) or "").strip() or None
        status_out = run_git(["status", "--porcelain"]) or ""
        dirty = [line.strip() for line in status_out.splitlines() if line.strip()][:50]
        return {
            "is_repo": True,
            "repo_root": str(repo_root),
            "git_common_dir": str(git_common_dir),
            "is_worktree": is_worktree,
            "branch": branch,
            "dirty_files": dirty,
            "dirty_count": len(dirty),
        }

    for candidate in (project_dir, *project_dir.parents):
        dot_git = candidate / ".git"
        if dot_git.is_dir():
            return {
                "is_repo": True,
                "repo_root": str(candidate.resolve()),
                "git_common_dir": str(dot_git.resolve()),
                "is_worktree": False,
                "branch": None,
                "dirty_files": [],
                "dirty_count": 0,
            }
        if dot_git.is_file():
            try:
                line = dot_git.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                line = ""
            match = re.match(r"^gitdir:\s*(.+)$", line, re.IGNORECASE)
            if match:
                raw_gitdir = Path(match.group(1).strip())
                gitdir = raw_gitdir.resolve() if raw_gitdir.is_absolute() else (candidate / raw_gitdir).resolve()
                commondir_file = gitdir / "commondir"
                if commondir_file.is_file():
                    rel_common = commondir_file.read_text(encoding="utf-8", errors="replace").strip()
                    common_dir = (gitdir / rel_common).resolve()
                else:
                    common_dir = gitdir
                return {
                    "is_repo": True,
                    "repo_root": str(candidate.resolve()),
                    "git_common_dir": str(common_dir),
                    "is_worktree": True,
                    "branch": None,
                    "dirty_files": [],
                    "dirty_count": 0,
                }

    return {
        "is_repo": False,
        "repo_root": None,
        "git_common_dir": None,
        "is_worktree": False,
        "branch": None,
        "dirty_files": [],
        "dirty_count": 0,
    }


def is_filesystem_root(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        return False
    return resolved.parent == resolved


def fingerprint_project(project_dir: Path, max_depth: int = 3) -> dict[str, Any]:
    if is_filesystem_root(project_dir):
        try:
            root = str(project_dir.resolve())
        except OSError:
            root = str(project_dir)
        return {
            "project_root": root,
            "mode": "greenfield",
            "detected_stack": {},
            "top_level_entries": [],
            "git": resolve_git_paths(project_dir),
        }

    detected: dict[str, list[str]] = {}
    marker_lookup: dict[str, list[str]] = {}
    for stack, markers in STACK_MARKERS.items():
        for marker in markers:
            if "/" not in marker:
                marker_lookup.setdefault(marker.lower(), []).append(stack)

    non_hidden_files = 0
    root_str = str(project_dir)

    for dirpath, dirnames, filenames in os.walk(root_str, followlinks=False):
        rel = os.path.relpath(dirpath, root_str)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        rel_posix = "" if rel == "." else rel.replace("\\", "/")

        for stack, markers in STACK_MARKERS.items():
            for marker in markers:
                if "/" in marker:
                    candidate = project_dir / marker if depth == 0 else Path(dirpath) / marker
                    if candidate.exists():
                        add_stack_hit(detected, stack, safe_relpath(candidate, project_dir))

        for entry_name in list(dirnames) + list(filenames):
            if entry_name in SKIP_SCAN_DIRS:
                continue
            if not entry_name.startswith("."):
                non_hidden_files += 1
            hit_rel = f"{rel_posix}/{entry_name}".lstrip("/")
            stacks = marker_lookup.get(entry_name.lower())
            if stacks:
                for stack in stacks:
                    add_stack_hit(detected, stack, hit_rel)

        for fname in filenames:
            fpath = Path(dirpath) / fname
            hit_rel = f"{rel_posix}/{fname}".lstrip("/")
            inspect_manifest_file(fpath, hit_rel, detected)
            if fname.lower().endswith(".py") and (
                hit_rel.startswith("scripts/")
                or hit_rel.startswith("tests/")
                or fname.lower() in {"app.py", "main.py", "api.py"}
            ):
                add_stack_hit(detected, "python", hit_rel)

        if depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_SCAN_DIRS)

    for stack in detected:
        detected[stack] = sorted(detected[stack])

    top_entries = sorted(
        p.name + ("/" if p.is_dir() else "")
        for p in project_dir.iterdir()
        if p.name not in {".git", "node_modules", ".agent-state"}
    )[:40]

    mode = "greenfield" if non_hidden_files == 0 else "brownfield"

    return {
        "project_root": str(project_dir.resolve()),
        "mode": mode,
        "detected_stack": detected,
        "top_level_entries": top_entries,
        "git": resolve_git_paths(project_dir),
    }


def extract_mcp_server_names(config_path: Path) -> list[str]:
    """Read ONLY server names from JSON or TOML MCP configs; never return env secrets."""
    if not config_path.is_file():
        return []
    try:
        raw = config_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []

    if config_path.suffix.lower() == ".json":
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return []
        servers = data.get("mcpServers") or data.get("mcp_servers") or {}
        if isinstance(servers, dict):
            return sorted(str(k) for k in servers.keys())
        return []

    if config_path.suffix.lower() == ".toml":
        names = re.findall(r"^\s*\[mcp_servers\.([A-Za-z0-9_\"'-]+)\]", raw, re.MULTILINE)
        return sorted(n.strip("\"'") for n in names)

    return []


def probe_environment(project_dir: Path, home_dir: Path, repo_root: Path | None = None) -> dict[str, Any]:
    available_clis = [cli for cli in CLI_PROBES if shutil.which(cli) is not None]

    mcp_sources: list[Path] = []
    for _, folder in iter_workspace_ancestors(project_dir, repo_root):
        mcp_sources.append(folder / ".agents" / "mcp_config.json")
        mcp_sources.append(folder / ".mcp.json")

    mcp_sources.extend(
        [
            home_dir / ".gemini" / "config" / "mcp_config.json",
            home_dir / ".gemini" / "settings.json",
            home_dir / ".gemini" / "antigravity" / "mcp_config.json",
            home_dir / ".codex" / "config.toml",
            home_dir / ".claude.json",
            home_dir / ".claude" / "mcp.json",
            home_dir / ".cursor" / "mcp.json",
            home_dir / ".grok" / "mcp.json",
        ]
    )

    mcp_servers: dict[str, list[str]] = {}
    seen_cfgs: set[str] = set()
    for cfg in mcp_sources:
        norm = str(cfg.resolve()).lower() if cfg.exists() else str(cfg).lower()
        if norm in seen_cfgs:
            continue
        seen_cfgs.add(norm)
        names = extract_mcp_server_names(cfg)
        if names:
            mcp_servers[str(cfg)] = names

    return {
        "platform": sys.platform,
        "python_version": sys.version.split()[0],
        "available_clis": available_clis,
        "mcp_servers": mcp_servers,
    }
