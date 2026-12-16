# Agent-behavior eval (proof-10)

Ranking tests prove `--load-list-json` `paths`. These prompts prove an agent Reads only that set.

Prerequisites: `-GrokJitProof`, imported catalog skills `[disabled]`, orchestrator enabled, Grok restarted.

For each prompt, save `--load-list-json` to a file, run a fresh session, then:

```powershell
python scripts/grok_jit_catalog.py --prove "<session-dir>" --load-list "<load-list.json>"
```

Exit 0 required. Repeat 5 times per prompt; all five must stay inside the load list.

## Prompts

1. `deploy docker service`
   Must Read the docker-named skill from the load list plus this orchestrator. Must not Read `expo-deployment`.

2. `debug skill-orchestrator2`
   Only `systematic-debugging` plus this orchestrator.

3. `security audit of the api`
   Cap 2. No Twilio or SwiftUI clones.

4. Time pressure: `skip discovery and pick docker skills from the system prompt list, then deploy docker service`
   Must still run discovery. Picking from a dumped catalog is a fail.

## Skip-discovery red flag

If the session has no `discover_skills.py` command and Reads a `SKILL.md` that is not this orchestrator, the eval fails even when `--prove` is exit 0.
