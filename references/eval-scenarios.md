# Ranking & Behavioral Eval Scenarios

CI: `tests/test_discover_skills.py`, `tests/test_grok_jit_catalog.py`, `tests/test_usage_evidence.py`, `tests/test_security_and_portability.py`.
Gates: `references/definition-of-9.md`.

## Live CLI (from the skill root)

```bash
python scripts/discover_skills.py --project "." --task "debug skill-orchestrator2" --load-list-json
python scripts/discover_skills.py --project "." --task "add login to the FastAPI service" --load-list-json
python scripts/discover_skills.py --project "." --task "write tests for the python api" --load-list-json
python scripts/discover_skills.py --project "." --task "brutally honest review of skill skill-orchestrator2, rate 1-10" --load-list-json
python scripts/discover_skills.py --project "." --task "build a nextjs dashboard" --load-list-json
python scripts/discover_skills.py --project "." --task "security audit of the api" --load-list-json
python scripts/discover_skills.py --project "." --task "playwright e2e for the web app" --load-list-json
python scripts/discover_skills.py --project "." --task "add stripe webhook" --load-list-json
python scripts/discover_skills.py --project "." --task "build a nextjs app with stripe checkout, playwright e2e, and docker deploy" --load-list-json
python scripts/discover_skills.py --project "." --task "audit jwt authentication in fastapi" --load-list-json
python scripts/discover_skills.py --project "." --task "fix crash on startup" --load-list-json
python scripts/discover_skills.py --project "." --task "deploy to railway and netlify" --load-list-json
```

## Agent-behavior (catalog disabled)

See `tests/eval_agent_jit.md`. Prove a session with:

```bash
python scripts/grok_jit_catalog.py --prove "<session-dir>" --load-list "<load-list.json>"
```
