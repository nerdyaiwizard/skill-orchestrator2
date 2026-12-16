# Changelog

All notable changes to `skill-orchestrator2` are documented here.

## [Unreleased]

## [3.0.1] - 2026-12-16

- Repo/code reviews penalize extra name stems (`instagrow`, `recipe`, `meet`) so Instagrow recovery and Google Meet attendance skills drop out of the closed list. `agent` and `code` stay generic qualifiers so `review-agent` / `code-reviewer` remain fallbacks.
- Live-shaped and eval-corpus cases cover `/skill-orchestrator2 review full repo` and product-owner “end to end review of the repo”.
- `install.py --verify` SHA-256s each `--target` dest and Grok hook `.py` files against the checkout, and warns when other harness copies exist but were skipped.
- Grok JIT `--project` is the git repo root of the event cwd, not a parent workspace folder.
- Grok JIT `read_file` of a listed skill no longer denies a second harness copy (Claude plugin cache vs Gemini). Deny reasons now name the blocked path and allowed skills because Grok drops `additionalContext` on deny. Tokens `list` and `load` are weak so "JIT load list" does not select `recipe-create-task-list`.
- Added `docs/USER_GUIDE.md` (operator how-to) and linked it from `SKILL.md`, `README.md`, and `references/usage.md`.
- Slash-command and product-name reviews (`/skill-orchestrator2 review full repo`) no longer match skill-authoring ranking.
- Agent default contract is `paths` / `agents` from `--load-list-json`; SessionStart, `SKILL.md`, protocol, and `AGENTS.global.md` no longer say `plan.must_load`.
- `--load-list-json` and compact plan entries now include `trust` and `security_flags`; compact `security_alerts` lists high-signal flags on plan skills.
- Discovery catalogs every skill it finds, including symlink targets and `skills.json` paths outside home/project/repo. Cycle detection remains. Untrusted scans still cap at 64KiB per file.
- Grok JIT state is session-scoped (`SKILL_ORCHESTRATOR_JIT_SESSION` / host session env). Orchestrator `SKILL.md` is identified by `scripts/grok_jit_catalog.py` so installer staging copies are allowed; a folder merely named `skill-orchestrator2` is not.
- `--run` refuses `-c` / `-e` inline eval flags. `--rollback` restores each `--target`. `load-skills.ps1` joins pretty-printed JSON for PowerShell 5.1.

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
