# Harness JIT contract (score 10)

Two layers. Do not mix them.

## 10-host (Host Runtime Injector)

On invoke of `skill-orchestrator2` / `skill-orchestrator`:

1. Run `discover_skills.py --project <workspace> --task <user prompt> --load-list-json`.
2. Inject this skill’s `SKILL.md` plus each `paths[].skill_md` body.
3. Do not inject the global skill catalog or other skill bodies.
4. If `gap` is `true`, inject only the loader, the `hint`, and `references/superpowers-and-dispatch.md` fallback defaults.

This repository cannot patch external host injectors directly. Claim **host-10** only when the host runtime natively implements this flow.

## 10-proof (Grok Hooks Enforcement)

Grok honors `[skills] disabled` (those skills leave the system prompt). `discover_skills.py` still walks the disk.

Grok discards allowing `UserPromptSubmit` stdout / `additionalContext`. Proof-10 therefore:

1. Disables imported catalog skills (orchestrator aliases `skill-orchestrator` and `skill-orchestrator2` stay enabled).
2. `UserPromptSubmit` runs discovery and writes `~/.grok/skill-orchestrator-jit-state.json`.
3. `SessionStart` emits a `systemMessage` reminder.
4. `PreToolUse` on `read_file|Read|read|grep|Grep|glob|Glob|run_terminal_command|Bash` denies off-list `SKILL.md` reads, greps, globs, and shell file reads, and attaches the closed load list as `additionalContext`.

### Install (opt-in)

```bash
python scripts/install.py --target grok --grok-jit-proof
```

Or on Windows PowerShell 5.1:

```powershell
.\install-skill-orchestrator.ps1 -GrokJitProof
```

Default install does **not** disable skills. `--grok-jit-proof` / `-GrokJitProof` copies hooks to `~/.grok/hooks/` and writes `~/.grok/skill-orchestrator-jit-disabled.json`. Merge `skills.disabled` into `~/.grok/config.toml` under `[skills]`, or pass `--write-grok-config` / `-WriteGrokConfig`, then restart Grok.

### Live proof

```bash
python scripts/grok_jit_catalog.py --prove "<session-dir>" --load-list "<load-list.json>"
```

Exit 0 = proof-10 for that turn. Host-10 remains unclaimed until implemented in the host injector.
