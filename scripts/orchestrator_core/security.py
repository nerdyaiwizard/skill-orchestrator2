"""Sandboxing, path redaction, and untrusted skill security scanning."""

from __future__ import annotations

import os
from pathlib import Path

from .constants import (
    MAX_SCRIPT_SCAN_BYTES,
    MAX_SCRIPT_SCAN_FILES,
    OPAQUE_BINARY_EXTS,
    SECURITY_PATTERNS,
    SKIP_SCAN_DIRS,
    SKIP_SCRIPT_TEXT_EXTS,
)


def path_is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def sandbox_roots(
    home_dir: Path,
    project_dir: Path | None = None,
    repo_root: Path | None = None,
) -> list[Path]:
    roots: list[Path] = []
    for item in (home_dir, project_dir, repo_root):
        if item is None:
            continue
        try:
            resolved = item.resolve()
        except OSError:
            continue
        if resolved not in roots:
            roots.append(resolved)
    return roots


def path_is_sandboxed(path: Path, roots: list[Path]) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        return False
    return any(path_is_under(resolved, root) for root in roots)


def safe_relpath(target: Path, base: Path) -> str:
    try:
        return str(target.relative_to(base)).replace("\\", "/")
    except ValueError:
        try:
            return os.path.relpath(str(target), str(base)).replace("\\", "/")
        except ValueError:
            return str(target)


def redact_path(path: str, home_dir: Path, project_dir: Path) -> str:
    try:
        resolved = Path(path).resolve()
    except OSError:
        return Path(path).name
    try:
        return "{project}/" + resolved.relative_to(project_dir.resolve()).as_posix()
    except ValueError:
        pass
    try:
        return "~/" + resolved.relative_to(home_dir.resolve()).as_posix()
    except ValueError:
        return resolved.name


def scan_text_security(content: str, trust: str) -> list[str]:
    if trust == "trusted:global":
        return []
    flags: list[str] = []
    for label, pattern in SECURITY_PATTERNS:
        if pattern.search(content):
            flags.append(label)
    return flags


def scan_skill_security(skill_dir: Path, skill_md_content: str, trust: str) -> list[str]:
    """Scan SKILL.md and bundled scripts/references for untrusted workspace or plugin skills."""
    if trust == "trusted:global":
        return []

    flags = scan_text_security(skill_md_content, trust)
    scan_roots: list[tuple[str, Path]] = []
    for rel_name in ("scripts", "references"):
        folder = skill_dir / rel_name
        if folder.is_dir():
            scan_roots.append((rel_name, folder))
    for extra in skill_dir.iterdir() if skill_dir.is_dir() else []:
        if extra.is_file() and extra.suffix.lower() in {".py", ".ps1", ".sh", ".js", ".ts", ".mjs"}:
            scan_roots.append(("root", extra))

    scanned = 0
    truncated = False
    for label_prefix, scan_root in scan_roots:
        if scanned >= MAX_SCRIPT_SCAN_FILES:
            truncated = True
            break
        files: list[Path]
        if scan_root.is_file():
            files = [scan_root]
            base = skill_dir
        else:
            files = []
            for dirpath, dirnames, filenames in os.walk(str(scan_root), followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if d not in SKIP_SCAN_DIRS)
                for fname in sorted(filenames):
                    files.append(Path(dirpath) / fname)
            base = scan_root

        for fpath in files:
            if scanned >= MAX_SCRIPT_SCAN_FILES:
                truncated = True
                break
            rel = safe_relpath(fpath, base)
            ext = fpath.suffix.lower()
            prefix = "script" if label_prefix != "references" else "reference"

            if ext in OPAQUE_BINARY_EXTS:
                flags.append(f"{prefix}:{rel}:opaque_binary")
                scanned += 1
                continue
            if ext in SKIP_SCRIPT_TEXT_EXTS:
                continue

            try:
                size = fpath.stat().st_size
                with fpath.open("rb") as fh:
                    raw_bytes = fh.read(MAX_SCRIPT_SCAN_BYTES)
            except OSError:
                continue
            scanned += 1
            if size > MAX_SCRIPT_SCAN_BYTES:
                truncated = True
                flags.append(f"{prefix}:{rel}:scan_truncated")

            if b"\x00" in raw_bytes[:1024]:
                flags.append(f"{prefix}:{rel}:opaque_binary")
                continue

            text = raw_bytes.decode("utf-8", errors="replace")
            for label, pattern in SECURITY_PATTERNS:
                if pattern.search(text):
                    flags.append(f"{prefix}:{rel}:{label}")

    if truncated and "scan_truncated" not in flags:
        flags.append("scan_truncated")
    return flags
