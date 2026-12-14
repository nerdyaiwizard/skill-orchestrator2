---
name: skill-orchestrator2
description: Use when starting non-trivial engineering, architecture, debugging, refactoring, automation, deployment, or end-to-end build work where multiple skills, custom agents, CLIs, or MCP servers may apply. Also use for /skill-orchestrator2, /skill-orchestrator, "which skills should I load", or "orchestrate skills for this task".
---

# Skill Orchestrator 2

Canonical skill: `skill-orchestrator2` (legacy alias: `skill-orchestrator`). Never load either as a selected worker skill.

## Workflow

1. **Classify Tier:**
   - **Tier 0** (one-file tweak / Q&A): skip discovery.
   - **Tier 1** (feature, bugfix, single service): run discovery + JIT load + `--mark-gate --run`.
   - **Tier 2** (greenfield, multi-service, infra/deploy): discovery + ledger (`--init-ledger`, `--log-handoff`) + structural subagent dispatch + gates.
2. **Discover** (`python`, or `py -3` on Windows / `python3` on POSIX):

```bash
python "<path-to-this-skill>/scripts/discover_skills.py" --project "." --task "<concise task summary>" --load-list-json
```

Compact JSON (no flag, `schema: 5`) returns counts + `plan.must_load` (`catalog.skills` is empty by design), plan-scoped `security_alerts`, and `mcp_servers` (`source: config_files`). `--load-list-json` is the agent default. `--full` is debug-only.

3. **Obey closed load list (`paths`, max 8):** Read **only** the listed `skill_md` files before claiming you applied them. Use `plan.phase_load` if a phase is empty, and surface `recommended_agents` when custom agents match. If `gap` is `true`, follow `hint` and consult `references/superpowers-and-dispatch.md` for process/domain fallbacks.
4. **Process & Structural Discipline:**
   - **Process-first:** When Superpowers (or equivalent process skills) apply, run process skills before implementation (`brainstorming` → `writing-plans` → `test-driven-development` → `systematic-debugging` → `requesting-code-review` → `verification-before-completion`).
   - **Structural dispatch:** For multi-file refactoring, cross-module architecture, or greenfield builds, dispatch an autonomous structural subagent (`invoke_subagent` / `run_workflow`) with write + command verification tools—avoid shallow partial patches.
   - **Untrusted guard:** Inspect `security_alerts` and scan non-builtin `SKILL.md` / `scripts/` / `references/` before running external scripts.
5. **Tier 2 Ledger:** Initialize with `--init-ledger --objective "..."` and record phase transitions via `--log-handoff`.
6. **Evidence Gate:** Verify with observed commands (`shell=False`, project cwd, `exit 0` required for `pass`):

```bash
python "<path-to-this-skill>/scripts/discover_skills.py" --project "." --mark-gate tests --gate-status pass --run "python -m unittest discover -s tests -q"
```

Three consecutive gate failures open `circuit_open`—escalate with two concrete options instead of looping. Reset with `--init-ledger` or `--reset-gates` on a new run.

## Guardrails

- User prompt > `AGENTS.md` > repo conventions > this skill.
- Security, data hygiene, and real verification beat speed; never fabricate outputs or skip failing checks.
- Never hardcode or pick skills from memory/system-prompt dumps without discovery; never mine empty compact `catalog.skills`.
- Proactive engineering: surface architectural risks, hidden edge cases, and high-ROI improvements upfront.

References: `references/superpowers-and-dispatch.md` (V1 process/structural routing & fallbacks) · `references/protocol.md` (Tier 2 & conflicts) · `references/usage.md` (evidence & Grok JIT) · `references/definition-of-9.md` (quality gates).
