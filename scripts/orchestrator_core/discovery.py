"""Skill & custom-agent filesystem discovery, frontmatter parsing, and OS-level cache."""

from __future__ import annotations

import fnmatch
import json
import os
import re
from pathlib import Path
from typing import Any

from .constants import (
    CACHE_FORMAT_VERSION,
    MAX_SKILL_MD_BYTES,
    SELF_SKILL_NAMES,
    SIZE_TIER_RANK,
    SKIP_SCAN_DIRS,
)
from .fingerprint import iter_workspace_ancestors
from .ledger import atomic_write_text
from .ranking import (
    classify_size_tier,
    collapse_by_canonical,
    compute_idf,
    load_bundles,
    match_bundles,
    plan_sort_key,
    score_skill,
    tokenize,
)
from .security import safe_relpath, sandbox_roots, scan_skill_security, scan_text_security


def discovery_sandbox_roots(
    home_dir: Path,
    project_dir: Path,
    repo_root: Path | None,
) -> list[Path]:
    """Sandbox plus workspace ancestors that discovery is allowed to walk."""
    allowed = sandbox_roots(home_dir, project_dir, repo_root)
    for _, folder in iter_workspace_ancestors(project_dir, repo_root, home_dir=home_dir):
        try:
            resolved = folder.resolve()
        except OSError:
            continue
        if resolved not in allowed:
            allowed.append(resolved)
    return allowed


def canonical_skill_name(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def is_self_skill_name(name: str) -> bool:
    canon = canonical_skill_name(name)
    return canon in {canonical_skill_name(item) for item in SELF_SKILL_NAMES}


def parse_frontmatter(text: str) -> dict[str, str]:
    """Parse minimal YAML frontmatter (name, description, model, tools, tags) without external packages."""
    cleaned = text.lstrip("\ufeff")
    match = re.match(r"^\s*---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", cleaned, re.DOTALL)
    if not match:
        return {}

    lines = match.group(1).splitlines()
    data: dict[str, str] = {}
    i = 0

    while i < len(lines):
        line = lines[i]
        key_match = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not key_match:
            i += 1
            continue

        key = key_match.group(1).strip().lower()
        val = key_match.group(2).strip()

        if val in {">", "|", ">-", "|-"}:
            folded: list[str] = []
            i += 1
            while i < len(lines) and (
                lines[i].startswith(" ") or lines[i].startswith("\t") or lines[i].strip() == ""
            ):
                folded.append(lines[i].strip())
                i += 1
            data[key] = " ".join(part for part in folded if part).strip()
            continue

        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        data[key] = val.strip()
        i += 1

    return data


def expand_skills_json(
    manifest_path: Path,
    home_dir: Path,
    project_dir: Path | None = None,
    repo_root: Path | None = None,
) -> list[Path]:
    """Expand paths declared inside a skills.json manifest file."""
    if not manifest_path.is_file():
        return []
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return []

    raw_entries: list[Any] = []
    if isinstance(raw, list):
        raw_entries = raw
    elif isinstance(raw, dict):
        for key in ("skills", "paths", "directories", "entries"):
            val = raw.get(key)
            if isinstance(val, list):
                raw_entries.extend(val)

    resolved_paths: list[Path] = []
    seen: set[str] = set()
    base_dir = manifest_path.parent

    for entry in raw_entries:
        path_str: str | None = None
        if isinstance(entry, str):
            path_str = entry.strip()
        elif isinstance(entry, dict):
            if entry.get("enabled") is False:
                continue
            cand = entry.get("path") or entry.get("dir") or entry.get("directory")
            if isinstance(cand, str):
                path_str = cand.strip()
        if not path_str:
            continue

        if path_str.startswith("~/") or path_str.startswith("~\\"):
            candidate = (home_dir / path_str[2:]).resolve()
        else:
            p = Path(path_str)
            candidate = p.resolve() if p.is_absolute() else (base_dir / p).resolve()

        key_norm = str(candidate).lower()
        if key_norm not in seen and candidate.exists():
            seen.add(key_norm)
            resolved_paths.append(candidate)

    return resolved_paths


def load_skillignore(project_dir: Path, repo_root: Path | None = None) -> list[str]:
    patterns: list[str] = []
    ancestors = iter_workspace_ancestors(project_dir, repo_root)
    for _, folder in reversed(ancestors):
        ignore_file = folder / ".skillignore"
        if not ignore_file.is_file():
            continue
        for raw in ignore_file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and line.lower() not in patterns:
                patterns.append(line.lower())
    return patterns


def is_ignored(skill_name: str, scope: str, patterns: list[str]) -> bool:
    for pat in patterns:
        if fnmatch.fnmatch(skill_name.lower(), pat) or fnmatch.fnmatch(f"{scope}:{skill_name}".lower(), pat):
            return True
    return False


def build_search_roots(
    project_dir: Path,
    home_dir: Path,
    include_external: bool,
    repo_root: Path | None = None,
) -> list[tuple[int, str, str, Path]]:
    """Return (precedence_rank, scope_label, trust_level, path) ordered highest to lowest."""
    roots: list[tuple[int, str, str, Path]] = []
    rank = 1

    def add_root(scope: str, trust: str, path: Path) -> None:
        nonlocal rank
        roots.append((rank, scope, trust, path))
        rank += 1

    add_root("cli-global", "unverified:user", home_dir / ".gemini" / "antigravity-cli" / "skills")
    add_root("cli-shared", "unverified:user", home_dir / ".gemini" / "skills")

    ancestors = iter_workspace_ancestors(project_dir, repo_root, home_dir=home_dir)
    for scope_label, folder in ancestors:
        add_root(scope_label, "unverified:workspace", folder / ".agents" / "skills")
        for extra_path in expand_skills_json(
            folder / ".agents" / "skills.json",
            home_dir,
            project_dir=project_dir,
            repo_root=repo_root,
        ):
            add_root(f"{scope_label}-manifest", "unverified:workspace", extra_path)
        add_root(f"{scope_label}-legacy", "unverified:workspace", folder / ".agent" / "skills")

    add_root("global", "unverified:user", home_dir / ".gemini" / "config" / "skills")
    for extra_path in expand_skills_json(
        home_dir / ".gemini" / "config" / "skills.json",
        home_dir,
        project_dir=project_dir,
        repo_root=repo_root,
    ):
        add_root("global-manifest", "unverified:user", extra_path)

    add_root("global-legacy", "unverified:user", home_dir / ".gemini" / "antigravity" / "global_skills")
    add_root("global-legacy", "unverified:user", home_dir / ".gemini" / "antigravity" / "skills")
    add_root("global-agents", "unverified:user", home_dir / ".agents" / "skills")
    add_root("cli-builtin", "trusted:global", home_dir / ".gemini" / "antigravity-cli" / "builtin" / "skills")

    plugins_root = home_dir / ".gemini" / "config" / "plugins"
    if plugins_root.is_dir():
        for plugin_dir in sorted(plugins_root.iterdir()):
            plugin_skills = plugin_dir / "skills"
            if plugin_skills.is_dir():
                add_root(f"plugin:{plugin_dir.name}", "external:plugin", plugin_skills)

    if include_external:
        for scope_label, folder in ancestors:
            add_root(f"{scope_label}-codex", "unverified:workspace", folder / ".codex" / "skills")
            add_root(f"{scope_label}-claude", "unverified:workspace", folder / ".claude" / "skills")
            add_root(f"{scope_label}-grok", "unverified:workspace", folder / ".grok" / "skills")
            add_root(f"{scope_label}-cursor", "unverified:workspace", folder / ".cursor" / "skills")
        add_root("global-codex", "unverified:user", home_dir / ".codex" / "skills")
        add_root("global-claude", "unverified:user", home_dir / ".claude" / "skills")
        add_root("global-grok-imported", "unverified:user", home_dir / ".grok" / "imported-cli-skills")
        add_root("global-grok-bundled", "unverified:user", home_dir / ".grok" / "bundled" / "skills")
        add_root("global-grok", "unverified:user", home_dir / ".grok" / "skills")
        add_root("global-cursor", "unverified:user", home_dir / ".cursor" / "skills")
        claude_plugins = home_dir / ".claude" / "plugins"
        if claude_plugins.is_dir():
            for dirpath, dirnames, _filenames in os.walk(str(claude_plugins), followlinks=False):
                rel = os.path.relpath(dirpath, str(claude_plugins))
                depth = 0 if rel == "." else rel.count(os.sep) + 1
                if Path(dirpath).name.lower() == "skills":
                    add_root(f"claude-plugin:{Path(dirpath).parent.name}", "external:plugin", Path(dirpath))
                if depth >= 6:
                    dirnames[:] = []
                else:
                    dirnames[:] = [d for d in dirnames if d not in SKIP_SCAN_DIRS]

    return roots


def build_agent_roots(
    project_dir: Path,
    home_dir: Path,
    include_external: bool,
    repo_root: Path | None = None,
) -> list[tuple[int, str, str, Path]]:
    """Return custom agent directories ordered by precedence."""
    roots: list[tuple[int, str, str, Path]] = []
    rank = 1

    def add_root(scope: str, trust: str, path: Path) -> None:
        nonlocal rank
        roots.append((rank, scope, trust, path))
        rank += 1

    add_root("cli-global", "unverified:user", home_dir / ".gemini" / "antigravity-cli" / "agents")
    add_root("cli-shared", "unverified:user", home_dir / ".gemini" / "agents")

    ancestors = iter_workspace_ancestors(project_dir, repo_root, home_dir=home_dir)
    for scope_label, folder in ancestors:
        add_root(scope_label, "unverified:workspace", folder / ".agents" / "agents")
        add_root(f"{scope_label}-legacy", "unverified:workspace", folder / ".agent" / "agents")

    add_root("global", "unverified:user", home_dir / ".gemini" / "config" / "agents")
    add_root("global-agents", "unverified:user", home_dir / ".agents" / "agents")

    plugins_root = home_dir / ".gemini" / "config" / "plugins"
    if plugins_root.is_dir():
        for plugin_dir in sorted(plugins_root.iterdir()):
            plugin_agents = plugin_dir / "agents"
            if plugin_agents.is_dir():
                add_root(f"plugin:{plugin_dir.name}", "external:plugin", plugin_agents)

    if include_external:
        for scope_label, folder in ancestors:
            add_root(f"{scope_label}-codex", "unverified:workspace", folder / ".codex" / "agents")
            add_root(f"{scope_label}-claude", "unverified:workspace", folder / ".claude" / "agents")
            add_root(f"{scope_label}-grok", "unverified:workspace", folder / ".grok" / "agents")
            add_root(f"{scope_label}-cursor", "unverified:workspace", folder / ".cursor" / "agents")
        add_root("global-codex", "unverified:user", home_dir / ".codex" / "agents")
        add_root("global-claude", "unverified:user", home_dir / ".claude" / "agents")
        add_root("global-grok", "unverified:user", home_dir / ".grok" / "agents")
        add_root("global-cursor", "unverified:user", home_dir / ".cursor" / "agents")

    return roots


def walk_skill_files(
    root: Path,
    max_depth: int = 5,
    allowed_roots: list[Path] | None = None,
) -> list[Path]:
    """Walk directory tree following symlinks safely with realpath cycle detection."""
    if root.is_file() and root.name.lower() == "skill.md":
        return [root]
    if not root.is_dir():
        return []

    found: list[Path] = []
    visited_real_dirs: set[str] = set()
    root_str = str(root)

    for dirpath, dirnames, filenames in os.walk(root_str, followlinks=True):
        real_dir = os.path.realpath(dirpath)
        if real_dir in visited_real_dirs:
            dirnames[:] = []
            continue
        visited_real_dirs.add(real_dir)

        try:
            rel = os.path.relpath(dirpath, root_str)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
        except ValueError:
            depth = 0
        if depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(
                d for d in dirnames if d not in SKIP_SCAN_DIRS and not d.startswith(".git")
            )

        for fname in filenames:
            if fname.lower() == "skill.md":
                found.append(Path(dirpath) / fname)

    return sorted(found, key=lambda p: str(p).lower())


def walk_agent_files(root: Path, allowed_roots: list[Path] | None = None) -> list[Path]:
    """Find custom agent definitions (agents/*.md or agents/*/agent.md) with cycle safety."""
    if not root.is_dir():
        return []
    found: list[Path] = []
    visited_real_dirs: set[str] = set()
    root_str = str(root)

    for dirpath, dirnames, filenames in os.walk(root_str, followlinks=True):
        real_dir = os.path.realpath(dirpath)
        if real_dir in visited_real_dirs:
            dirnames[:] = []
            continue
        visited_real_dirs.add(real_dir)

        try:
            rel = os.path.relpath(dirpath, root_str)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
        except ValueError:
            depth = 0
        if depth >= 1:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(
                d for d in dirnames if d not in SKIP_SCAN_DIRS and not d.startswith(".git")
            )

        for fname in sorted(filenames):
            low = fname.lower()
            if depth == 0 and low.endswith(".md") and low not in {"readme.md", "skill.md"}:
                found.append(Path(dirpath) / fname)
            elif depth == 1 and low == "agent.md":
                found.append(Path(dirpath) / fname)

    return sorted(found, key=lambda p: str(p).lower())


def list_relative_files(base_dir: Path) -> list[str]:
    if not base_dir.is_dir():
        return []
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(str(base_dir), followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_SCAN_DIRS)
        for fname in sorted(filenames):
            files.append(safe_relpath(Path(dirpath) / fname, base_dir))
    return sorted(files)


def catalog_cache_path(project_dir: Path | None = None, home_dir: Path | None = None) -> Path:
    """Resolve user-level cache path so read-only discovery never dirties project repos."""
    del project_dir
    override = os.environ.get("SKILL_ORCHESTRATOR_CACHE_DIR", "").strip()
    if override:
        return Path(override) / "catalog-cache.json"
    if home_dir is not None and home_dir.resolve() != Path.home().resolve():
        return home_dir / ".cache" / "skill-orchestrator2" / "catalog-cache.json"
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
    else:
        xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
        base = Path(xdg) if xdg else (Path.home() / ".cache")
    return base / "skill-orchestrator2" / "catalog-cache.json"


def load_record_cache(project_dir: Path | None = None, home_dir: Path | None = None) -> dict[str, Any]:
    path = catalog_cache_path(project_dir, home_dir=home_dir)
    if not path.is_file():
        return {"version": CACHE_FORMAT_VERSION, "records": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return {"version": CACHE_FORMAT_VERSION, "records": {}}
    if not isinstance(data, dict) or data.get("version") != CACHE_FORMAT_VERSION:
        return {"version": CACHE_FORMAT_VERSION, "records": {}}
    records = data.get("records")
    if not isinstance(records, dict):
        records = {}
    return {"version": CACHE_FORMAT_VERSION, "records": records}


def save_record_cache(
    project_dir: Path | None,
    cache: dict[str, Any],
    home_dir: Path | None = None,
) -> None:
    path = catalog_cache_path(project_dir, home_dir=home_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        path,
        json.dumps({"version": CACHE_FORMAT_VERSION, "records": cache.get("records", {})}, ensure_ascii=False),
    )


def apply_plugin_namespace(name: str, scope: str) -> str:
    if scope.startswith("plugin:"):
        plugin_name = scope.split(":", 1)[1].strip().lower()
        if plugin_name and not name.startswith(f"{plugin_name}:"):
            return f"{plugin_name}:{name}"
    return name


def discover_agents(
    project_dir: Path,
    home_dir: Path,
    detected_stack: dict[str, list[str]],
    task_text: str,
    include_external: bool,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    task_tokens = tokenize(task_text)
    seen_by_name: dict[str, dict[str, Any]] = {}
    shadowed: list[dict[str, str]] = []
    scanned_roots: list[str] = []
    seen_real_roots: set[str] = set()
    allowed = discovery_sandbox_roots(home_dir, project_dir, repo_root)

    for rank, scope, trust, root in build_agent_roots(
        project_dir,
        home_dir,
        include_external,
        repo_root=repo_root,
    ):
        if not root.is_dir():
            continue
        real_root = os.path.realpath(str(root)).lower()
        if real_root in seen_real_roots:
            continue
        seen_real_roots.add(real_root)
        scanned_roots.append(str(root))

        for agent_file in walk_agent_files(root, allowed_roots=allowed):
            try:
                content = agent_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            meta = parse_frontmatter(content)
            default_name = agent_file.parent.name if agent_file.name.lower() == "agent.md" else agent_file.stem
            raw_name = (meta.get("name") or default_name).strip().lower()
            name = apply_plugin_namespace(raw_name, scope)

            description = meta.get("description", "").strip()
            if not description:
                for line in content.lstrip("\ufeff").splitlines():
                    stripped = line.strip()
                    if stripped and not stripped.startswith("---") and not stripped.startswith("#"):
                        description = stripped[:240]
                        break

            approx_tokens = max(1, len(content) // 4)
            record: dict[str, Any] = {
                "name": name,
                "description": description,
                "scope": scope,
                "trust": trust,
                "precedence": rank,
                "agent_md": str(agent_file.resolve()),
                "model": meta.get("model", ""),
                "approx_tokens": approx_tokens,
                "security_flags": scan_text_security(content, trust),
            }

            if name in seen_by_name:
                shadowed.append(
                    {
                        "name": name,
                        "shadowed_scope": scope,
                        "shadowed_path": record["agent_md"],
                        "active_scope": seen_by_name[name]["scope"],
                    }
                )
                continue

            record["size_tier"] = classify_size_tier(approx_tokens)
            seen_by_name[name] = record

    collected_agents = list(seen_by_name.values())
    idf_agents = compute_idf(collected_agents)
    for rec in collected_agents:
        score, reasons = score_skill(
            rec, task_tokens, detected_stack, [], task_text=task_text, idf=idf_agents
        )
        rec["relevance_score"] = score
        rec["matched_reasons"] = reasons
    agents, alias_shadowed = collapse_by_canonical(collected_agents, path_field="agent_md")
    shadowed.extend(alias_shadowed)
    agents.sort(key=plan_sort_key)
    return {
        "scanned_agent_roots": scanned_roots,
        "agent_count": len(agents),
        "agents": agents,
        "shadowed_agents": shadowed,
    }


def discover_skills(
    project_dir: Path,
    home_dir: Path,
    skill_root: Path,
    detected_stack: dict[str, list[str]],
    task_text: str,
    include_external: bool,
    repo_root: Path | None = None,
    use_cache: bool = False,
) -> dict[str, Any]:
    ignore_patterns = load_skillignore(project_dir, repo_root=repo_root)
    bundles = load_bundles(skill_root, project_dir, repo_root=repo_root)
    active_bundles = match_bundles(bundles, detected_stack, task_text)
    task_tokens = tokenize(task_text)

    seen_by_name: dict[str, dict[str, Any]] = {}
    shadowed: list[dict[str, str]] = []
    ignored: list[dict[str, str]] = []
    scanned_roots: list[str] = []
    seen_real_roots: set[str] = set()
    allowed = discovery_sandbox_roots(home_dir, project_dir, repo_root)
    cache = (
        load_record_cache(project_dir, home_dir=home_dir)
        if use_cache
        else {"version": CACHE_FORMAT_VERSION, "records": {}}
    )
    cache_records: dict[str, Any] = cache["records"]
    cache_dirty = False

    for rank, scope, trust, root in build_search_roots(
        project_dir,
        home_dir,
        include_external,
        repo_root=repo_root,
    ):
        if not root.exists():
            continue
        real_root = os.path.realpath(str(root)).lower()
        if real_root in seen_real_roots:
            continue
        seen_real_roots.add(real_root)
        scanned_roots.append(str(root))

        for skill_md in walk_skill_files(root, allowed_roots=allowed):
            skill_dir = skill_md.parent
            try:
                stat = skill_md.stat()
                size = stat.st_size
                if size > MAX_SKILL_MD_BYTES:
                    continue
                cache_key = f"{skill_md.resolve()}::{stat.st_mtime_ns}::{size}::{trust}::{scope}"
            except OSError:
                continue

            cached = cache_records.get(cache_key) if use_cache else None
            if isinstance(cached, dict) and cached.get("name"):
                record = dict(cached)
                raw_name = record["name"].split(":")[-1]
            else:
                try:
                    content = skill_md.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue

                meta = parse_frontmatter(content)
                raw_name = (meta.get("name") or skill_dir.name).strip().lower()
                if is_self_skill_name(raw_name):
                    continue
                name = apply_plugin_namespace(raw_name, scope)

                if is_ignored(name, scope, ignore_patterns) or is_ignored(raw_name, scope, ignore_patterns):
                    ignored.append({"name": name, "scope": scope, "path": str(skill_md.resolve())})
                    continue

                description = meta.get("description", "").strip()
                if not description:
                    for line in content.lstrip("\ufeff").splitlines():
                        stripped = line.strip()
                        if stripped and not stripped.startswith("---") and not stripped.startswith("#"):
                            description = stripped[:240]
                            break

                char_count = len(content)
                approx_tokens = max(1, char_count // 4)
                record = {
                    "name": name,
                    "description": description,
                    "scope": scope,
                    "trust": trust,
                    "precedence": rank,
                    "skill_md": str(skill_md.resolve()),
                    "scripts": list_relative_files(skill_dir / "scripts"),
                    "references": list_relative_files(skill_dir / "references"),
                    "line_count": len(content.splitlines()),
                    "approx_tokens": approx_tokens,
                    "size_tier": classify_size_tier(approx_tokens),
                    "security_flags": scan_skill_security(skill_dir, content, trust),
                }
                if use_cache:
                    cache_records[cache_key] = dict(record)
                    cache_dirty = True

            if is_self_skill_name(record.get("name", "")):
                continue
            name = record["name"]
            if is_ignored(name, scope, ignore_patterns) or is_ignored(raw_name, scope, ignore_patterns):
                ignored.append({"name": name, "scope": scope, "path": record.get("skill_md", "")})
                continue

            if name in seen_by_name:
                shadowed.append(
                    {
                        "name": name,
                        "shadowed_scope": scope,
                        "shadowed_path": record["skill_md"],
                        "active_scope": seen_by_name[name]["scope"],
                    }
                )
                continue

            seen_by_name[name] = record

    if use_cache and cache_dirty:
        save_record_cache(project_dir, {"records": cache_records}, home_dir=home_dir)

    collected = list(seen_by_name.values())
    idf = compute_idf(collected)
    for rec in collected:
        score, reasons = score_skill(
            rec, task_tokens, detected_stack, active_bundles, task_text=task_text, idf=idf
        )
        rec["relevance_score"] = score
        rec["matched_reasons"] = reasons
    skills, alias_shadowed = collapse_by_canonical(collected)
    shadowed.extend(alias_shadowed)
    skills.sort(key=plan_sort_key)

    agents_info = discover_agents(
        project_dir=project_dir,
        home_dir=home_dir,
        detected_stack=detected_stack,
        task_text=task_text,
        include_external=include_external,
        repo_root=repo_root,
    )

    return {
        "scanned_roots": scanned_roots,
        "skill_count": len(skills),
        "active_bundles": active_bundles,
        "skills": skills,
        "shadowed_duplicates": shadowed,
        "ignored_skills": ignored,
        "scanned_agent_roots": agents_info["scanned_agent_roots"],
        "agent_count": agents_info["agent_count"],
        "agents": agents_info["agents"],
        "shadowed_agents": agents_info["shadowed_agents"],
    }
