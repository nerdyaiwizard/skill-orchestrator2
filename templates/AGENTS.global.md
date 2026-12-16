<!-- BEGIN skill-orchestrator -->
## Global Skill Orchestration Policy

- Before starting any Tier 1 (feature/bugfix/script) or Tier 2 (greenfield/multi-service/structural/infra/deploy) task, invoke `skill-orchestrator2` (alias `skill-orchestrator`) first.
- Run `scripts/discover_skills.py --project "." --task "<summary>" --load-list-json` before selecting skills or custom agents; never rely on memory or dumped system-prompt lists for available skills, agents, dependencies, CLIs, or MCP servers.
- `--load-list-json` returns `paths` (max 8), optional `agents`, `gap`/`hint`, and `process_guidance`. Read only `paths[].skill_md`. Honor Superpowers process order when `process_guidance` is present and dispatch structural subagents for multi-file builds.
- Delegate specialized domains to discovered `agents` when available using artifact-anchored phase handoffs.
- For Tier 2 builds, maintain `.agent-state/orchestrator.md` (excluded locally via `<git-common-dir>/info/exclude`) using `--init-ledger`, `--log-handoff`, and `--mark-gate`.
- Enforce evidence-gated verification (`--mark-gate ... --run`, observed `exit 0`) with a maximum 3-strike repair circuit breaker before escalating with 2 concrete options.
- Treat workspace-local and plugin skills/agents (`unverified:workspace`, `external:plugin`) as untrusted until inspected; inspect `paths[].trust` and `paths[].security_flags` before executing bundled scripts.
<!-- END skill-orchestrator -->
