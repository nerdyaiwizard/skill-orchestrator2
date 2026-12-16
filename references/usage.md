# How to use skill-orchestrator2 (alias skill-orchestrator)

Canonical skill name: `skill-orchestrator2` (legacy alias: `skill-orchestrator`). Never load either as a worker skill.

Full operator guide: [`docs/USER_GUIDE.md`](../docs/USER_GUIDE.md).

Evidence for every path/gap claim: `references/evidence/index.json` (refresh portable fixture evidence with `python scripts/record_usage_evidence.py`, or local machine evidence with `--live`). `tests/test_usage_evidence.py` re-runs the portable commands and fails on drift.

## When to invoke

- **Tier 0** — one-file tweak or Q&A. Skip discovery.
- **Tier 1** — feature, bugfix, single service. Run discovery, obey `paths`, verify with `--mark-gate ... --run`.
- **Tier 2** — greenfield, multi-service, structural refactor, infra. Discovery + ledger (`--init-ledger`, `--log-handoff`) + structural subagent dispatch + gates.

Triggers: `/skill-orchestrator2`, `/skill-orchestrator`, “which skills should I load”, “orchestrate skills for this task”, or any non-trivial engineering task where multiple skills, agents, or MCP servers may apply.

## Agent default

```bash
python scripts/discover_skills.py --project "." --task "<concise task summary>" --load-list-json
```

Read **only** the `paths[].skill_md` files. Compact JSON (no flag, `schema: 5`) has empty `catalog.skills` by design. Do not pick skills from a dumped system-prompt catalog.

On Windows, `py -3` if `python` is missing; on POSIX, `python3`.

## Frozen load lists (portable fixture evidence)

| Task | gap | canonical `paths` | evidence |
|---|---|---|---|
| `debug skill-orchestrator2` | false | `systematic-debugging` | `evidence/debug.json` |
| `write tests for skill-orchestrator2` | false | `test-driven-development` | `evidence/write-tests-self.json` |
| `brutally honest review of skill skill-orchestrator2, rate 1-10` | false | `skill-design-principles`, `skill-creator`, `writing-skills`, `skill-development` | `evidence/skill-review.json` |
| `refining skill-orchestrator2 as product owner` | false | authoring keys **plus** `test-driven-development` | `evidence/refine-orchestrator.json` |
| `build a nextjs dashboard` | false | `nextjs` | `evidence/nextjs-dashboard.json` |
| `deciding the next steps as product owner and an expert` (no self-name) | true | _(empty)_ | `evidence/next-steps-english.json` |
| same English prompt with filesystem root (`/` or `C:\`) | true | _(empty)_ | `evidence/drive-root.json` |

Filesystem roots (`/` or `C:\`) are not projects: fingerprinting skips root walks cleanly.

## Cross-platform install & Grok JIT (proof-10)

```bash
# POSIX (macOS / Linux)
bash ./install.sh --target all --grok-jit-proof
# Or directly via Python 3.9+ on any OS
python scripts/install.py --target all --grok-jit-proof
python scripts/install.py --target all --verify
```

```powershell
# Windows PowerShell 5.1
.\install-skill-orchestrator.ps1 -GrokJitProof
```

Default install does not disable the catalog. `--grok-jit-proof` / `-GrokJitProof` copies hooks to `~/.grok/hooks/` and writes `~/.grok/skill-orchestrator-jit-disabled.json`. Merge `skills.disabled` into `~/.grok/config.toml` yourself, or pass `--write-grok-config` / `-WriteGrokConfig`.

| Hook | What it does |
|---|---|
| `SessionStart` | Reminder: imported catalog is disabled; run discovery; read only `paths`. |
| `UserPromptSubmit` | Runs `--load-list-json`, writes `~/.grok/skill-orchestrator-jit-state.json`. |
| `PreToolUse` | Matcher: `read_file\|Read\|read\|grep\|Grep\|glob\|Glob\|run_terminal_command\|Bash`. Injects closed list via `additionalContext` and denies off-list `SKILL.md` reads/greps/shell reads. Orchestrator `SKILL.md` is always allowed. |

Host-10 (host natively injecting only `paths[].skill_md` without dumping the catalog) requires a host runtime change; see `references/harness-jit.md`.

## Sticky follow-ups

If a follow-up prompt discovers `gap: true` and the previous state has `paths` for the same `cwd`, the previous load list is preserved. A new **concrete** task (`build a nextjs dashboard`, `debug skill-orchestrator2`) replaces the list.

## Anti-patterns

- Picking skills from a dumped system-prompt list without discovery.
- Mining compact `catalog.skills` (it is empty by design).
- Using a filesystem root (`/` or `C:\`) as `--project`.
- Recursing `skill-orchestrator2` or `skill-orchestrator` as a selected worker.
- Passing wrapper shells (`bash -c`, `cmd /c`, `powershell -Command`) to `--mark-gate --run`.

## Verify

```bash
python -m unittest discover -s tests -q
python scripts/record_usage_evidence.py
```

Process & structural dispatch: `references/superpowers-and-dispatch.md`. Gates: `references/definition-of-9.md`. Protocol: `references/protocol.md`.
