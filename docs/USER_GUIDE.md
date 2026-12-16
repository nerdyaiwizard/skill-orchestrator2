# skill-orchestrator2 user guide

This skill is a **router**. It picks a closed set of other `SKILL.md` files for the current task. It is not a domain worker. Never load `skill-orchestrator2` or `skill-orchestrator` as one of the selected skills.

Canonical name: `skill-orchestrator2` (legacy alias: `skill-orchestrator`).

Agent-lean contract: `SKILL.md`. Evidence tables and JIT install notes: `references/usage.md`. Tier 2 protocol: `references/protocol.md`. Process fallbacks: `references/superpowers-and-dispatch.md`.

---

## 1. What it does

Most agent hosts dump dozens of skills into context. That wastes tokens and mixes conflicting instructions. This orchestrator:

1. Scans skill trees on disk (workspace, user-global, plugins, Grok/Claude/Codex/Cursor copies, `skills.json`, symlinks).
2. Ranks them against the **task text** and the project stack.
3. Returns at most **8** `SKILL.md` paths (`--load-list-json`).
4. Optionally lists matching **custom agents**.
5. Optionally enforces that closed list on Grok via SessionStart / UserPromptSubmit / PreToolUse hooks.

You (or the agent) then **Read only those files** and do the work.

---

## 2. When to invoke

| Tier | Kind of work | What to run |
| --- | --- | --- |
| **0** | One-file tweak, rename, Q&A | Skip discovery. Just do the work. |
| **1** | Feature, bugfix, single service, repo review | Discover → obey `paths` → `--mark-gate ... --run` |
| **2** | Greenfield, multi-service, structural refactor, infra/deploy | Discover → `--init-ledger` → structural subagents → `--log-handoff` → gates |

Triggers: `/skill-orchestrator2`, `/skill-orchestrator`, “which skills should I load”, “orchestrate skills for this task”, or any non-trivial engineering task where several skills, agents, or MCP servers may apply.

---

## 3. How to prompt it

The slash command **invokes** the orchestrator. The rest of the sentence is the **task**. Ranking uses the task, not the product name.

Write **stack + verb + object** in the first sentence.

**Good**

```text
/skill-orchestrator2 add login to the FastAPI service
/skill-orchestrator2 debug the Next.js dashboard 500 on /api/session
/skill-orchestrator2 write pytest for the billing routes
/skill-orchestrator2 review full repo end to end
/skill-orchestrator2 brutally honest review of skill skill-orchestrator2
```

**Weak**

```text
/skill-orchestrator2
/skill-orchestrator2 help
/skill-orchestrator2 next steps
```

`--project` must be the repo (usually `.`). `/` and `C:\` are not projects; discovery returns `gap: true`.

### Review vs skill-authoring

- `review full repo` / `/skill-orchestrator2 review this codebase` → code-review skills.
- `review of skill skill-orchestrator2` / `review this skill skill-reviewer` → skill-authoring skills (`writing-skills`, `skill-design-principles`, …).

The product name in the slash command does not flip a repo review into a skill-authoring review.

---

## 4. The agent loop (copy-paste)

From the project root. On Windows use `py -3` if `python` is missing; on POSIX use `python3` if `python` is missing.

**Grok install path:**

`~\.grok\imported-cli-skills\skill-orchestrator2\scripts\discover_skills.py`

**Repo checkout path:**

`scripts/discover_skills.py` inside the skill-orchestrator2 clone.

```powershell
py -3 "$env:USERPROFILE\.grok\imported-cli-skills\skill-orchestrator2\scripts\discover_skills.py" --project "." --task "add login to the FastAPI service" --load-list-json
```

```bash
python3 scripts/discover_skills.py --project "." --task "add login to the FastAPI service" --load-list-json
```

That JSON is the **closed load list**. It is `schema: 5`.

| Field | Meaning |
| --- | --- |
| `paths` | Max 8 skills. Each has `name`, `canonical`, `skill_md`, `score`, `why`, `trust`, `security_flags`. |
| `agents` | Present only when custom agents matched. Dispatch those. |
| `gap` | `true` when nothing ranked. Follow `hint`. |
| `hint` | Set when `gap` is true. |
| `process_guidance` | Set for structural/fallback work. Honor Superpowers order. |

Compact JSON (no `--load-list-json`) is **telemetry**: empty `catalog.skills`, `plan.must_load`, MCP names. Do not use it as the agent load list. `--full` is debug-only.

### After discovery

1. Read **only** `paths[].skill_md`.
2. Inspect `paths[].trust` and `paths[].security_flags` before running bundled scripts.
3. If `agents` is present, hand those agents the work with artifact-anchored prompts.
4. If `gap` is `true`, write a 5-line micro-spec and follow `references/superpowers-and-dispatch.md`. Do not invent skill paths from a dumped catalog.
5. If Superpowers skills appear (`brainstorming`, `writing-plans`, `test-driven-development`, `systematic-debugging`, `requesting-code-review`, `verification-before-completion`), run them **in that order** before implementation.

---

## 5. Closed-list discipline

Grok with `--grok-jit-proof` injects the list on UserPromptSubmit and **denies** off-list `SKILL.md` reads (Read / grep / glob / Bash / `run_terminal_command`).

- The orchestrator’s own `SKILL.md` is always allowed (detected via `scripts/grok_jit_catalog.py` next to it).
- A folder merely named `skill-orchestrator2` is not enough.
- Follow-ups: if the new prompt is `gap: true` and `cwd` is unchanged, the previous `paths` stick. A new concrete task replaces the list.
- Parallel sessions: set `SKILL_ORCHESTRATOR_JIT_SESSION` (or rely on `GROK_SESSION_ID` / `CLAUDE_SESSION_ID` / `TERM_SESSION_ID`) so they do not share `~/.grok/skill-orchestrator-jit-state.json`. Override the file with `SKILL_ORCHESTRATOR_JIT_STATE`.

Do not pick skills from a system-prompt dump. Compact `catalog.skills` is empty on purpose.

---

## 6. Worked examples

### Debug a failure (Tier 1)

Prompt: `debug the FastAPI login 500`

Expect `paths` to include `systematic-debugging` when that skill is installed. Read it, find the root cause, then implement. Gate:

```powershell
py -3 "...\discover_skills.py" --project "." --mark-gate tests --gate-status pass --run "python -m unittest discover -s tests -q"
```

### Feature on a known stack (Tier 1)

Prompt: `build a nextjs dashboard with playwright e2e`

Expect Next.js / Playwright skills when they exist. Honor TDD if `test-driven-development` is in `paths`. Mark `tests` and `build` gates with real commands (`python -m unittest`, `npm test`, `npx tsc --noEmit`).

### Repo review vs skill review

Prompt: `/skill-orchestrator2 review full repo end to end` → code-review skills.

Prompt: `brutally honest review of skill skill-orchestrator2, rate 1-10` → skill-authoring skills. The orchestrator skill itself is excluded from `paths`.

### Gap (no matching skill)

Prompt is vague (`next steps as product owner`) or `--project` is `C:\`. JSON has `"gap": true`, `"paths": []`. Write a 5-line micro-spec. Use the domain fallback table in `references/superpowers-and-dispatch.md`. Do not mine a catalog dump.

### Tier 2 greenfield

```powershell
py -3 "...\discover_skills.py" --project "." --init-ledger --objective "Ship billing API"
py -3 "...\discover_skills.py" --project "." --log-handoff --phase "Phase 1" --files "src/api.py" --interfaces "POST /v1/charge" --commands "pytest -q (0)" --risks "rate limit pending" --next-inputs "e2e suite"
py -3 "...\discover_skills.py" --project "." --mark-gate tests --gate-status pass --run "python -m unittest discover -s tests -q"
```

Ledger files: `.agent-state/orchestrator.md` and `orchestrator.json` (gitignored via `<git-common-dir>/info/exclude`). Dispatch a structural subagent for multi-file work. Do not leave call sites and tests for later.

---

## 7. Install (Grok)

From the skill-orchestrator2 checkout:

```powershell
py -3 scripts\install.py --target grok --grok-jit-proof
py -3 scripts\install.py --target all --verify
```

```powershell
.\install-skill-orchestrator.ps1 -Target grok -GrokJitProof
```

That copies the skill to `~\.grok\imported-cli-skills\skill-orchestrator2` and writes:

| Path | Role |
| --- | --- |
| `~\.grok\hooks\skill-orchestrator-jit.json` | SessionStart, UserPromptSubmit, PreToolUse |
| `~\.grok\hooks\*.py` | Hook implementations |
| `~\.grok\skill-orchestrator-jit-disabled.json` | Names to disable in the imported catalog |

**Merge into Grok config** (replaces `[skills].disabled`; other tables stay):

```powershell
py -3 scripts\grok_jit_catalog.py --merge-config "$env:USERPROFILE\.grok\config.toml" --disabled-json "$env:USERPROFILE\.grok\skill-orchestrator-jit-disabled.json"
```

Or install with `--write-grok-config` / `-WriteGrokConfig`. The installer copies `config.toml` to `config.toml.bak-jit` first.

`skill-orchestrator2` is kept **off** the disabled list.

Optional: `-WireGlobalAgentsHook` appends `templates/AGENTS.global.md` into `~\.gemini\AGENTS.md`.

Start a **new Grok session** after install or config merge.

POSIX:

```bash
python3 scripts/install.py --target grok --grok-jit-proof --write-grok-config
```

Other targets: `antigravity`, `claude`, `codex`, `cursor`, or `all`. Rollback: `--rollback --target grok` restores the latest backup under the dest parent `.backups/`.

---

## 8. Evidence gates

`--mark-gate <name> --gate-status pass|fail --run "<command>"` runs the command with `shell=False` in `--project`.

- `pass` requires observed exit **0**.
- Three consecutive `fail` values set `circuit_open` on that gate. Stop looping; give two concrete options. Reset with `--init-ledger` or `--reset-gates`.

**Allowed examples:** `python -m unittest discover -s tests -q`, `npm test`, `npx tsc --noEmit`.

**Refused:** `bash -c`, `sh -c`, `cmd /c`, `powershell -Command`, `pwsh -c`, `python -c`, `node -e`, `rm -rf`, destructive inline patterns.

---

## 9. Where skills come from

Highest to lowest precedence (duplicates collapse by canonical name):

1. CLI override trees (`~/.gemini/antigravity-cli/skills`, `~/.gemini/skills`)
2. Workspace ancestors up to the git root (`.agents/skills`, `.agent/skills`, workspace `skills.json`)
3. User-global (`~/.gemini/config/skills`, `~/.agents/skills`, …)
4. Antigravity builtins — the only `trusted:global` tier
5. Plugins as `<plugin>:<skill>`
6. Cross-CLI trees (`.codex/skills`, `.claude/skills`, `.grok/imported-cli-skills`, `.grok/bundled/skills`, `.cursor/skills`) unless `--antigravity-only`

Symlinked skill/agent directories and `skills.json` paths are **catalogued wherever they resolve**. Cycle detection still stops loops. Skills are not dropped for living outside home/project/repo.

`trust` values you will see: `trusted:global`, `unverified:workspace`, `unverified:user`, `external:plugin`. Empty `security_flags` is not a security guarantee. High-signal flags (`prompt_injection_override`, secret exfil, destructive shell, opaque binary) also appear on `paths[]` and in compact `security_alerts` for plan skills. Read the files; do not execute untrusted scripts unread.

Discovery cache lives in `%LOCALAPPDATA%\skill-orchestrator2` (Windows) or `~/.cache/skill-orchestrator2` (POSIX). Read-only discovery does not dirty the git worktree.

---

## 10. Anti-patterns and troubleshooting

| Symptom | What to do |
| --- | --- |
| Agent loads 20 skills from a dump | Re-run `--load-list-json`. Read only `paths`. |
| Compact JSON has `"skills": []` | Expected. Use `--load-list-json`. |
| `gap: true` | Tighten the task. Check `--project`. Use the fallback matrix. |
| PreToolUse: `Hook denied: off-list SKILL.md` | That file is not in `paths`. Discover again or stay on-list. |
| Slash-command review loaded authoring skills | Use `review full repo`, not `review of skill …`. |
| Gates refuse `python -c` | Put the script in a file; pass `python path\to\tests`. |
| `circuit_open` | Stop retrying. `--reset-gates` or `--init-ledger`. |
| Parallel agents clobber the load list | Set `SKILL_ORCHESTRATOR_JIT_SESSION`. |
| Installer tests fail in a temp folder | Current builds identify the orchestrator by `scripts/grok_jit_catalog.py`. Reinstall from this checkout. |
| Filesystem root as `--project` | Use the repo directory. |

Precedence when instructions conflict: **current user prompt > project AGENTS.md > repo conventions > this skill**. Security and real verification beat speed.

---

## 11. Verify the install

```powershell
py -3 -m unittest discover -s tests -q
py -3 scripts\record_usage_evidence.py
py -3 scripts\discover_skills.py --project "." --task "debug skill-orchestrator2" --load-list-json
py -3 scripts\install.py --target all --verify
```

Expect `paths` to include `systematic-debugging` when that skill exists on the host. Frozen evidence: `references/evidence/index.json`.
