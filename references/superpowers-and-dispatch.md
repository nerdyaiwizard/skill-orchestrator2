# Superpowers Routing, Structural Dispatch & Domain Fallbacks

Consolidated process and execution standards inherited from V1 and unified with V3 discovery. Use this guide alongside `discover_skills.py --load-list-json` (and as a structured fallback when `gap: true` or when no specialized domain skills are installed on the host).

---

## 1. Phase-by-Phase Process Priority

When matching skills are installed (discovered via `discover_skills.py`), process skills take precedence over ad-hoc coding:

| Project Phase | Canonical Skill | Mandate |
| :--- | :--- | :--- |
| **Ideation & Scoping** | `brainstorming` | Run before designing features, new components, or behavioral changes. |
| **Planning & Architecture** | `writing-plans` | Required when work spans multiple steps or modules; outputs concrete specs & verification steps. |
| **Feature Implementation** | `test-driven-development` | Write failing tests first (`RED` → `GREEN` → `REFACTOR`); real checks only, no mock pass-throughs. |
| **Bug Investigation** | `systematic-debugging` | Trigger immediately on test failures, crashes, tracebacks, or unexpected behavior—root-cause before patching. |
| **Parallel Execution** | `dispatching-parallel-agents` | Fan out independent tasks with zero shared write state across subagents or workflows. |
| **Pre-Merge Review** | `requesting-code-review` / `receiving-code-review` | Defect-first diff audit for edge cases, regressions, and security before completion. |
| **Verification Gate** | `verification-before-completion` | Run real verification commands (`--mark-gate ... --run`) and observe `exit 0` before claiming done. |

---

## 2. Autonomous Structural Dispatch Standard

When a task involves multi-file structural refactoring, directory reorganization, schema/API boundary changes, or a new end-to-end build:

1. **Dispatch Autonomous Execution:** Use `invoke_subagent` (or `run_workflow` for fan-out/staged pipelines) with write + command/test permissions, or execute systematically against a written plan.
2. **Zero Shallow Patches:** Update import graphs, tests, configurations, and call sites cleanly end-to-end—never leave the last 10% for the user.
3. **Continuous Verification:** Run unit tests, typechecks, linters, and smoke checks after structural edits.
4. **Proactive Product-Owner Critique:** Flag architectural debt, security risks, or simpler high-leverage designs before committing to brittle paths.

---

## 3. Domain Fallback Matrix (When `gap: true` or Minimal Host Catalog)

If `discover_skills.py` returns `gap: true` (no local domain skill installed for the prompt), apply these engineering defaults directly without hallucinating non-existent skill paths:

| Domain | Focus Areas & Verification Expectations |
| :--- | :--- |
| **Modern Web & UI** | Framework conventions (Next.js/React/Tailwind), responsive layout, accessibility (ARIA/contrast), typecheck + build + browser smoke check. |
| **APIs & Databases** | Schema & migration safety, auth/authz boundaries, input validation, parameterized queries, integration tests against real routes. |
| **Edge & Bot / Mini Apps** | Webhook signature verification, auth/initData checks, CDN cache headers, live endpoint verification. |
| **Mobile & Store Releases** | Signed build configs, reproducible CLI pipelines, metadata & store-policy validation. |
| **Cloud & Data Pipelines** | Explicit IAM least privilege, schema validation, dry-run/cost awareness, idempotent transforms. |
| **AI & LLM Integrations** | Official SDK patterns, structured output validation, streaming/timeout handling, secret hygiene. |
| **DevOps, CI & Containers** | Multi-stage reproducible builds, pinned versions, non-root containers, CI matrix across target OSes. |
| **Skill & Tool Authoring** | Follow `writing-skills` / host customization specs, TDD with pressure scenarios, zero hardcoded user paths. |
