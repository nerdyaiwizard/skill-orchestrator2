# Score ladder (`skill-orchestrator2`)

| Score | Meaning |
|---|---|
| **8** | Six 9.0 gates pass; debug still loaded macOS `build-run-debug`; security loaded six clones; compact dumped off-plan alerts; MCP names had no source label. |
| **9** | Owner exclusivity, security cluster cap 2, plan-scoped alerts, MCP `config_files`. Extra tasks (Playwright, Stripe) hold. |
| **9.5** | Compact `schema: 5`: empty `catalog.skills`, empty off-plan `security_alerts`, MCP labeled `config_files`, `--load-list-json` agent default, multi-domain stack retention, synonym intents (`authentication`/`jwt`, `crash`), zero repo dirtying via OS user cache, hardened JIT & `--run` enforcement, and portable cross-OS CI. |
| **10** | Host natively injects only `paths[].skill_md` after discovery without dumping the full catalog (`references/harness-jit.md`). Proof-10 via Grok hooks is verified locally; Host-10 requires a host injector patch. |

## Core Gate Matrix (`--load-list-json`)

| Task | Expected Result |
|---|---|
| `debug skill-orchestrator2` | `systematic-debugging` |
| `security audit of the api` | capped at 2 security skills (`security-best-practices` / `deep-security-scan` / `security-scan`) |
| skill review + rate 1–10 | skill-authoring set; no `skill-creator-claude` duplicate, no rate-limit false positives |
| `add login to the FastAPI service` | `auth` / `fastapi-auth`; zero unrelated vendor auth |
| `write tests for the python api` | one `test-driven-development` / `pytest-patterns` |
| `build a nextjs dashboard` | `nextjs` |
| `playwright e2e for the web app` | `playwright` |
| `add stripe webhook` | `stripe-best-practices` (and related) |
| `deploy docker service` | docker-named skill only |
| `build a nextjs app with stripe checkout, playwright e2e, and docker deploy` | retains representatives across mentioned stacks (`nextjs`, `stripe`, `playwright`, `docker`) |
| `audit jwt authentication in fastapi` | security/auth skills (not `gap: true`) |
| `fix crash on startup` | `systematic-debugging` when available (not CI-only skills) |
| `deploy to railway and netlify` | retains both vendors rather than crowding out one with duplicates |
| compact skill-review | `schema: 5`, `catalog.skills: []`, plan-scoped `security_alerts`, `mcp_servers.source: config_files` |

CI: `python -m unittest discover -s tests -v`.

Refresh live-shaped fixture (anonymized, no bodies):

```bash
python scripts/discover_skills.py --project "." --task "" --dump-live-fixture tests/fixtures/live_shaped_catalog.json
```
