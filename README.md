# skill-orchestrator2

[![CI](https://github.com/nerdyaiwizard/skill-orchestrator2/actions/workflows/ci.yml/badge.svg)](https://github.com/nerdyaiwizard/skill-orchestrator2/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)

Zero-dependency, multi-harness skill and custom-agent orchestrator with **Just-In-Time (JIT) closed load lists**, **Superpowers process routing**, **autonomous structural subagent dispatch**, **untrusted skill security scanning**, and **exit-code-verified execution gates**.

---

## Why `skill-orchestrator2`?

Most agent setups either dump dozens of `SKILL.md` files into context (wasting tokens and causing cross-skill interference) or rely on brittle static lists. `skill-orchestrator2` consolidates three generations of orchestration tooling:

- **Process & Structural Discipline (V1):** Enforces process-first execution (`brainstorming` → `writing-plans` → `test-driven-development` → `systematic-debugging` → `requesting-code-review` → `verification-before-completion`), autonomous multi-file structural dispatch, and clean domain fallbacks when no local skill matches.
- **Ledger & Verified Gates (V2.3):** Maintains `.agent-state/orchestrator.md` + `orchestrator.json` (excluded locally via `.git/info/exclude`), requires `--mark-gate ... --run` (`shell=False`) with observed `exit 0` for `pass`, and opens a **3-strike circuit breaker** on repeated gate failures.
- **Modular JIT Discovery & Enforcement (V3):** Zero-dependency Python 3.9+ engine (`scripts/orchestrator_core/`) returning token-lean `schema: 5` compact telemetry or a closed `--load-list-json` (max 8 `paths`), plus optional Grok `SessionStart` / `UserPromptSubmit` / `PreToolUse` enforcement hooks (`proof-10`).

---

## Architecture

```mermaid
flowchart TB
    Entry["SKILL.md (Lean JIT Loader & Process Contract)"] --> CLI["scripts/discover_skills.py"]
    Entry --> Hooks["hooks/ (SessionStart · UserPromptSubmit · PreToolUse)"]
    CLI --> Core["scripts/orchestrator_core/ (Python 3.9+ stdlib only)"]
    Core --> FP["fingerprint.py (Stack, Manifests, Git Worktrees, MCP Configs)"]
    Core --> SEC["security.py (Sandbox, Injection/Exfil Scanner, Path Redaction)"]
    Core --> DISC["discovery.py (Multi-Harness Roots & OS User Cache)"]
    Core --> RANK["ranking.py (IDF, bundles.json, Multi-Stack, Agent Routing)"]
    Core --> LEDGER["ledger.py (Atomic State, Phase Handoffs, 3-Strike Breaker)"]
    Hooks --> JIT["scripts/grok_jit_catalog.py"]
```

---

Operator how-to: **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)**.

## Quickstart

### Cross-Platform Install (macOS, Linux, Windows)

```bash
# Dry-run across Antigravity, Grok, Claude Code, Codex, and Cursor
python3 scripts/install.py --target all --dry-run

# POSIX wrapper (macOS / Linux)
bash ./install.sh --target antigravity,grok

# Install with Grok JIT enforcement hooks and legacy V1 collision cleanup
python3 scripts/install.py --target all --grok-jit-proof --remove-legacy-orchestrator
```

### Windows PowerShell 5.1

```powershell
.\install-skill-orchestrator.ps1 -DryRun
.\install-skill-orchestrator.ps1 -WireGlobalAgentsHook
.\install-skill-orchestrator.ps1 -GrokJitProof -RemoveLegacyOrchestrator
```

---

## Usage

### 1. Discover Closed JIT Load List (Agent Default)

```bash
python scripts/discover_skills.py --project "." --task "build a nextjs app with playwright e2e" --load-list-json
```

Returns `schema: 5` JSON containing `gap`, `hint` (if `gap: true`), `paths` (max 8 `SKILL.md` files with `canonical` name, `score`, `why`, `trust`, and `security_flags`), optional `agents`, and `process_guidance` when structural/fallback guidance applies.

- Read **only** the `paths[].skill_md` files returned. Inspect `paths[].trust` and `paths[].security_flags` before running bundled scripts.
- Compact mode (default when `--load-list-json` is omitted) leaves `catalog.skills: []` intentionally, scopes `security_alerts` to plan skills that have high-signal flags, and labels `mcp_servers` with `{source: "config_files", names: [...]}` (never reading env secrets).
- Discovery caches parsed metadata in your user OS cache directory (`$LOCALAPPDATA/skill-orchestrator2` on Windows, `~/.cache/skill-orchestrator2` on POSIX) so **read-only discovery never dirties clean git repositories**.

### 2. Tier 2 State Ledger & Evidence-Gated Verification

```bash
python scripts/discover_skills.py --project "." --init-ledger --objective "Ship API service"
python scripts/discover_skills.py --project "." --log-handoff --phase "Phase 1" --files "src/api.py" --interfaces "POST /v1/items" --commands "pytest -q (0)" --risks "none" --next-inputs "e2e suite"
python scripts/discover_skills.py --project "." --mark-gate tests --gate-status pass --run "python -m unittest discover -s tests -q"
```

- `--mark-gate pass|fail` requires `--run` (`shell=False`, working directory `--project`).
- `pass` is refused unless observed exit code is `0`; wrapper shells (`bash -c`, `sh -c`, `cmd /c`, `powershell -Command`) and destructive inline patterns are rejected.
- Three consecutive `fail` markings open `circuit_open` on that gate. Reset with `--init-ledger` or `--reset-gates`.

---

## Supported Skill & Agent Roots

Discovers and deduplicates across (highest to lowest precedence):
1. CLI overrides (`~/.gemini/antigravity-cli/skills`, `~/.gemini/skills`)
2. Workspace ancestors up to repo root (`.agents/skills`, `.agents/skills.json`, `.agent/skills`)
3. User global (`~/.gemini/config/skills`, `~/.gemini/config/skills.json`, `~/.agents/skills`)
4. Builtins (`~/.gemini/antigravity-cli/builtin/skills` — the only `trusted:global` tier)
5. Plugins (`~/.gemini/config/plugins/*/skills` — namespaced as `<plugin>:<skill>`)
6. Cross-CLI roots (`.codex/skills`, `.claude/skills`, `.claude/plugins`, `.grok/imported-cli-skills`, `.grok/bundled/skills`, `.cursor/skills`) unless `--antigravity-only` is passed.

---

## Security & Trust Model

- **Trust Tiers:** Only Antigravity builtins are `trusted:global`; workspace, cross-CLI, manifest, and plugin skills are scanned for prompt-injection overrides, secret exfiltration, destructive shell commands, encoded shell execution, and opaque binaries.
- **Discovery walks:** Symlinked skill/agent trees and `skills.json` paths are catalogued wherever they resolve. `realpath` cycle detection still stops loops. Untrusted skills are scanned (64KiB per file), not dropped.
- **Grok JIT Proof (`proof-10` vs `host-10`):** When `--grok-jit-proof` is enabled, `PreToolUse` enforces closed `SKILL.md` reads across `read_file`/`Read`/`grep`/`glob`/`Bash`/`run_terminal_command` using strict parent and resolved-path checks. Native catalog omission (`host-10`) depends on the host runtime injector (`references/harness-jit.md`).

---

## Repository Layout

```text
skill-orchestrator2/
├── SKILL.md                          # Lean loader & unified orchestration contract
├── bundles.json                      # Word-boundary multi-skill relevance packs
├── install.sh / install-skill-orchestrator.ps1
├── scripts/
│   ├── discover_skills.py            # Backwards-compatible CLI shim
│   ├── grok_jit_catalog.py           # Grok disabled-list, hook enforcer & session prover
│   ├── install.py                    # Cross-platform zero-dep installer & rollback
│   ├── record_usage_evidence.py      # Portable fixture & live evidence recorder
│   └── orchestrator_core/            # Modular Python 3.9+ engine
├── hooks/                            # SessionStart, UserPromptSubmit, PreToolUse hooks
├── references/                       # Protocol, Superpowers/dispatch guide, eval gates, evidence
├── templates/AGENTS.global.md        # Optional global policy snippet
└── tests/                            # 110 unit, ranking, JIT, security & portability tests
```

---

## Verification & Testing

```bash
# Run full portable unit & integration test suite
python -m unittest discover -s tests -v

# Verify portable evidence fixtures
python scripts/record_usage_evidence.py

# Opt-in verification against local host catalog
SKILL_ORCHESTRATOR_LIVE_TESTS=1 python -m unittest tests.test_usage_evidence -v
```

Latest verified run: **110 tests passed in 12.736s** (`exit 0`).

## License

[MIT](LICENSE)
