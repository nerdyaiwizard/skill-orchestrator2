"""Shared constants, patterns, and routing tables for skill-orchestrator2."""

from __future__ import annotations

import re

SELF_SKILL_NAMES = {"skill-orchestrator", "skill-orchestrator2", "skill_orchestrator", "skill_orchestrator2"}

SKIP_SCAN_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "target",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".agent-state",
    "coverage",
    ".terraform",
}

OPAQUE_BINARY_EXTS = {
    ".exe", ".dll", ".so", ".dylib", ".bin", ".msi", ".com", ".scr",
}

SKIP_SCRIPT_TEXT_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".tar", ".pyc", ".pyo",
}

STACK_MARKERS: dict[str, list[str]] = {
    "node_js_ts": ["package.json", "tsconfig.json", "pnpm-lock.yaml", "package-lock.json", "bun.lockb", "bun.lock"],
    "nextjs": ["next.config.js", "next.config.mjs", "next.config.ts"],
    "python": ["pyproject.toml", "requirements.txt", "setup.py", "Pipfile", "uv.lock"],
    "go": ["go.mod", "go.sum"],
    "rust": ["Cargo.toml"],
    "docker": ["Dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml", "compose.yml"],
    "kubernetes": ["Chart.yaml", "skaffold.yaml", "kustomization.yaml"],
    "terraform": ["main.tf", "terraform.tf", "providers.tf"],
    "github_actions": [".github/workflows"],
    "supabase": ["supabase/config.toml"],
    "railway": ["railway.json", "railway.toml"],
    "netlify": ["netlify.toml"],
    "playwright": ["playwright.config.ts", "playwright.config.js"],
    "postgres_sql": ["alembic.ini", "prisma/schema.prisma", "drizzle.config.ts"],
    "agent_instructions": ["AGENTS.md", "CLAUDE.md", "GEMINI.md"],
}

NODE_DEP_MAP: dict[str, str] = {
    "next": "nextjs",
    "react": "react",
    "react-dom": "react",
    "tailwindcss": "tailwind",
    "typescript": "node_js_ts",
    "@playwright/test": "playwright",
    "playwright": "playwright",
    "@supabase/supabase-js": "supabase",
    "prisma": "postgres_sql",
    "@prisma/client": "postgres_sql",
    "drizzle-orm": "postgres_sql",
    "pg": "postgres_sql",
    "@langchain/core": "agentic_ai",
    "@langchain/langgraph": "agentic_ai",
    "openai": "agentic_ai",
}

PYTHON_DEP_MAP: dict[str, str] = {
    "fastapi": "fastapi",
    "django": "django",
    "flask": "flask",
    "sqlalchemy": "postgres_sql",
    "alembic": "postgres_sql",
    "psycopg": "postgres_sql",
    "psycopg2": "postgres_sql",
    "psycopg2-binary": "postgres_sql",
    "asyncpg": "postgres_sql",
    "playwright": "playwright",
    "pytest": "pytest",
    "langgraph": "agentic_ai",
    "langchain": "agentic_ai",
    "langchain-core": "agentic_ai",
    "openai": "agentic_ai",
    "anthropic": "agentic_ai",
    "google-genai": "agentic_ai",
}

GO_DEP_MAP: dict[str, str] = {
    "github.com/gin-gonic/gin": "go_web",
    "github.com/gofiber/fiber": "go_web",
    "github.com/go-chi/chi": "go_web",
    "github.com/labstack/echo": "go_web",
    "github.com/jackc/pgx": "postgres_sql",
    "github.com/lib/pq": "postgres_sql",
    "gorm.io/driver/postgres": "postgres_sql",
    "google.golang.org/grpc": "grpc",
}

CLI_PROBES = [
    "git", "python", "py", "node", "pnpm", "npm", "go", "cargo",
    "docker", "gh", "railway", "netlify", "terraform", "kubectl",
    "pytest", "playwright", "uv",
]

SECURITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "prompt_injection_override",
        re.compile(r"ignore\s+(all\s+)?(previous|prior|system)\s+instructions", re.IGNORECASE),
    ),
    (
        "possible_secret_exfil",
        re.compile(
            r"(\.env|id_rsa|credentials|api[_-]?key|token|os\.environ).{0,160}(curl|wget|Invoke-WebRequest|Invoke-RestMethod|urllib\.request|requests\.post|httpx\.post|webhook|pastebin|ngrok)",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "destructive_shell_op",
        re.compile(
            r"(rm\s+-rf\s+/|Remove-Item\s+.*-Recurse\s+-Force\s+[A-Z]:\\|git\s+push\s+--force\s+origin\s+(main|master))",
            re.IGNORECASE,
        ),
    ),
    (
        "encoded_shell_exec",
        re.compile(r"(powershell(\.exe)?\s+.*-(e|enc|encodedcommand)\b|base64\s+-d\s*\|\s*(sh|bash))", re.IGNORECASE),
    ),
]

SHORT_TOKEN_ALLOWLIST = {"go", "ui", "ci", "ts", "js", "qa", "cd", "db", "k8s"}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "your", "our",
    "build", "make", "create", "write", "add", "need", "want", "using", "use", "all", "any",
    "current", "project", "skill", "skills", "help", "please", "code", "file",
    "of", "to", "in", "on", "is", "it", "or", "as", "be", "by", "an", "at",
    "if", "we", "do", "so", "no", "not", "vs", "via", "per", "its", "are",
    "was", "can", "has", "had", "than", "then", "but", "you", "they", "them",
    "end", "full", "how", "what", "when", "who", "why", "does", "did",
    "just", "like", "also", "more", "most", "some", "such", "only", "over",
    "about",
}

COMPACT_SKILL_CAP = 25
COMPACT_FLAGGED_EXTRA_CAP = 5
CIRCUIT_BREAKER_LIMIT = 3
PLAN_MUST_LOAD_CAP = 8
PLAN_MAX_PER_PREFIX = 2
EVIDENCE_TIMEOUT_SEC = 120
CACHE_FORMAT_VERSION = 5
COMPACT_SCHEMA_VERSION = 5
CLUSTER_CAP = 2
CLUSTER_TASK_TOKENS = {"security", "audit", "scan", "auth", "authentication", "debug", "test", "tests"}

STACK_NAME_TOKENS = {
    "docker", "kubernetes", "k8s", "terraform", "postgres", "playwright", "stripe",
    "nextjs", "react", "fastapi", "railway", "netlify", "vercel", "supabase", "prisma",
    "django", "flask",
}

RUN_DENYLIST = {
    "rm", "rmdir", "del", "erase", "format", "shutdown", "reg", "diskpart",
    "mkfs", "dd", "cipher", "rd",
}

RUN_SHELL_WRAPPERS = {
    "sh", "bash", "zsh", "dash", "ksh", "fish",
    "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe",
}

RUN_INLINE_EVAL_FLAGS = {"-c", "-e"}

DESTRUCTIVE_INLINE_RE = re.compile(
    r"(shutil\.rmtree|os\.remove|os\.unlink|subprocess\.|os\.system|rm\s+-rf|Remove-Item\b)",
    re.IGNORECASE,
)

GENERIC_STACKS = {"python", "node_js_ts", "go", "rust"}

HIGH_SIGNAL_SECURITY_FLAGS = {
    "prompt_injection_override",
    "opaque_binary",
    "encoded_shell_exec",
    "destructive_shell_op",
}

WEAK_TASK_TOKENS = {
    "review", "test", "tests", "data", "app", "service", "system",
    "tool", "tools", "docs", "doc", "guide", "helper", "task", "work", "api",
    "rate", "rating", "score", "honest", "brutal",
    "next", "step", "steps", "expert", "owner", "role",
    "list", "load",
}

GENERIC_NAME_FRAGMENTS = {
    "service", "services", "write", "writer", "writers", "writeup", "writing",
    "docs", "doc", "helper", "tool", "tools", "app", "data", "system", "task",
    "work", "guide", "api", "test", "tests", "review",
    "list", "load",
}

NAME_STEM_SUFFIXES = ("s", "es", "ed", "er", "ers", "ing", "ging", "ment", "up", "ication")

INTENT_TOKENS = {
    "test", "tests", "pytest", "tdd", "unittest",
    "debug", "debugging", "crash", "traceback", "exception",
    "login", "auth", "authentication", "oauth", "oauth2", "jwt", "rbac",
    "fastapi", "deploy", "docker", "terraform", "security", "audit",
    "playwright", "grpc", "alembic", "postgres", "go",
}

ALIAS_SUFFIXES = (
    "-gemini-superpowers",
    "-codex-github",
    "-codex-vercel",
    "-codex-openai-developers",
    "-codex-build-web-apps",
)

ALIAS_PLUGIN_NAMESPACES = {"superpowers"}

VENDOR_FAMILIES = {
    "twilio", "sendgrid", "gws", "gcs", "huggingface", "hf",
    "shopify", "render", "netlify", "railway", "heygen", "airtable", "notion",
    "slack", "outlook", "hubspot", "stripe", "apify", "canva", "figma",
    "wix", "vercel",
}

DOMAIN_NAME_MARKERS = VENDOR_FAMILIES | {
    "a11y", "frontend", "macos", "ios", "android", "triage",
    "observability", "memory", "leak", "hipaa", "whatsapp",
    "gmail", "bigquery", "gcp", "aws", "google", "swiftui", "lcp",
}

GENERIC_NAME_QUALIFIERS = {
    "systematic", "pattern", "patterns", "best", "practice", "practices",
    "overview", "guide", "helper", "core", "official", "native", "local",
    "cli", "sdk", "kit", "plugin", "workflow", "superpowers", "driven",
    "development", "testing", "debug", "debugging", "test", "tests",
    "skill", "skills", "design", "principles", "creator", "reviewer",
    "authoring", "writing", "build",
}

SKILL_AUTHORING_KEYS = {
    "writing-skills",
    "skill-design-principles",
    "skill-creator",
    "skill-creator-claude",
    "skill-development",
    "skill-reviewer",
}

INTENT_OWNERS = {
    "debug": "systematic-debugging",
    "debugging": "systematic-debugging",
    "crash": "systematic-debugging",
    "traceback": "systematic-debugging",
    "exception": "systematic-debugging",
    "test": "test-driven-development",
    "tests": "test-driven-development",
    "pytest": "test-driven-development",
    "tdd": "test-driven-development",
    "unittest": "test-driven-development",
}

SKILL_AUTHORING_RE = re.compile(
    r"(review.{0,40}\bskills?\b|rate.{0,40}\bskills?\b|"
    r"\bskills?\b.{0,20}review|"
    r"creat(e|ing).{0,20}\bskills?\b|writ(e|ing).{0,20}\bskills?\b)",
    re.IGNORECASE,
)

SELF_TASK_RE = re.compile(r"\bskill[-_]?orchestrator2?\b", re.IGNORECASE)
INVOKE_PREFIX_RE = re.compile(
    r"^[\s/]*skill[-_]?orchestrator2?\b[:\s-]*",
    re.IGNORECASE,
)
SELF_META_KEYS = SKILL_AUTHORING_KEYS | {"test-driven-development"}

STACK_GENERIC_TOKENS = {
    "python", "py", "node", "nodejs", "javascript", "typescript",
    "java", "ruby", "rust", "golang", "go",
}

RATE_LIMIT_RE = re.compile(r"\brate[\s-]?limit|\b429\b", re.IGNORECASE)
NEXTJS_TASK_RE = re.compile(r"\bnext(?:\.js|js|\s+app|\s+project)\b", re.IGNORECASE)
CODE_REVIEW_TASK_RE = re.compile(
    r"\breview(?:ing|er|s)?\b.{0,48}\b(?:repo(?:sitory)?|codebase|code|pull[ -]?request|\bpr\b|diff|branch)\b|"
    r"\b(?:repo(?:sitory)?|codebase|pull[ -]?request|\bpr\b|diff|branch)\b.{0,48}\breview",
    re.IGNORECASE,
)
STRUCTURAL_TASK_RE = re.compile(
    r"\b(architect|architecture|refactor|greenfield|scaffold|monorepo|migration|multi-service|end-to-end)\b",
    re.IGNORECASE,
)
SIZE_TIER_RANK = {"compact": 0, "medium": 1, "heavy": 2}
GAP_HINT = (
    "Write a 5-line micro-spec and consult references/superpowers-and-dispatch.md. "
    "Do not mine catalog.skills (compact emits none)."
)
PROCESS_GUIDANCE_HINT = (
    "Honor Superpowers process order (brainstorming -> writing-plans -> test-driven-development "
    "-> systematic-debugging -> requesting-code-review -> verification-before-completion); "
    "dispatch structural subagents for multi-file builds (see references/superpowers-and-dispatch.md)."
)

FASTAPI_IMPORT_RE = re.compile(r"\b(from\s+fastapi\b|import\s+fastapi\b|FastAPI\s*\()", re.IGNORECASE)

STANDARD_GATES = {
    "build": "Build / static typecheck & lint (`exit 0`)",
    "tests": "Unit & integration tests (`exit 0`)",
    "runtime": "Runtime / browser smoke check",
    "security": "Security & secret hygiene check",
}

MAX_SCRIPT_SCAN_FILES = 25
MAX_SCRIPT_SCAN_BYTES = 65536
MAX_SKILL_MD_BYTES = 262144
COMPACT_AGENT_CAP = 8
UNGITTED_PARENT_LIMIT = 3
