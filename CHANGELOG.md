# Changelog

All notable changes to `skill-orchestrator2` are documented here.

## [3.0.0] - 2026-12-14

### Consolidated & Added
- **Unified V1 + V2.3 + V3 Architecture**: Combined V1's Superpowers phase-by-phase routing, autonomous structural subagent dispatch, domain fallback matrix, and proactive engineering standards with V2.3/V3's dynamic discovery, IDF + bundle ranking, `.agent-state/` ledger, 3-strike circuit breaker, and Grok JIT enforcement hooks.
- **Modular Core (`scripts/orchestrator_core/`)**: Decomposed the 2,853-line `discover_skills.py` monolith into focused modules (`constants.py`, `fingerprint.py`, `security.py`, `discovery.py`, `ranking.py`, `ledger.py`) with zero external dependencies (`Python >= 3.9`) while maintaining backwards-compatible CLI and module imports.
- **Cross-Platform Installer (`scripts/install.py` & `install.sh`)**: Added universal installation, SHA-256 verification, stale-file pruning, backup/rollback, and multi-harness targeting across Antigravity, Grok CLI, Claude Code, Codex CLI, and Cursor alongside updated `install-skill-orchestrator.ps1`.
- **Multi-Domain & Synonym Ranking Fixes**: Fixed secondary-stack dropping in multi-stack prompts (e.g., Next.js + Stripe + Playwright + Docker), expanded vendor deduplication when multiple vendors are requested, added `authentication`/`jwt`/`oauth2`/`rbac` and `crash`/`traceback`/`exception` intent mappings, and surfaced matching custom agents (`recommended_agents`) in plans.
- **GitHub Actions CI & Portable Fixtures**: Added cross-OS CI matrix (`ubuntu-latest`, `windows-latest`, `macos-latest` on Python 3.9 & 3.12), restored `tests/eval_agent_jit.md`, and added deterministic fixture-backed evidence verification.

### Security & Bug Fixes
- **Zero Repo Dirtying on Read-Only Discovery**: Moved `catalog-cache.json` from `<project>/.agent-state/` to the user's OS cache directory (`SKILL_ORCHESTRATOR_CACHE_DIR` / `$LOCALAPPDATA` / `~/.cache`).
- **Hardened Grok JIT `PreToolUse` Hook**: Replaced substring checks in `is_orchestrator_path` and `is_allowed_skill_md` with strict parent/resolved-path checks, and added inspection of shell/grep/glob payloads targeting off-list `SKILL.md` files.
- **Hardened `--mark-gate --run`**: Blocked wrapper shells (`bash -c`, `sh -c`, `cmd /c`, `powershell -Command`, `pwsh -c`) and inline eval flags (`python -c`, `node -e`).
- **Isolated Test Suite & PII Scrubbing**: Isolated `test_inject_load_list_emits_additional_context` from `~/.grok/` state and removed all user-specific machine paths from fixtures and evidence.

## [2.3.0] - 2026-12-11
- Added `schema: 5` compact output (`catalog.skills: []`, plan-scoped `security_alerts`, labeled `mcp_servers`), `--load-list-json`, Grok JIT catalog hooks (`proof-10`), and `eval_corpus.json`.

## [1.0.0]
- Initial static Superpowers routing matrix and DeepCoder structural dispatch skill.
