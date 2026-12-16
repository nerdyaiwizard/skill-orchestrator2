"""Relevance scoring, bundle matching, canonical alias collapsing, and JIT plan selection."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from .constants import (
    ALIAS_PLUGIN_NAMESPACES,
    ALIAS_SUFFIXES,
    CLUSTER_CAP,
    CODE_REVIEW_TASK_RE,
    COMPACT_AGENT_CAP,
    COMPACT_SCHEMA_VERSION,
    COMPACT_SKILL_CAP,
    DOMAIN_NAME_MARKERS,
    GAP_HINT,
    GENERIC_NAME_FRAGMENTS,
    GENERIC_NAME_QUALIFIERS,
    GENERIC_STACKS,
    HIGH_SIGNAL_SECURITY_FLAGS,
    INTENT_OWNERS,
    INTENT_TOKENS,
    INVOKE_PREFIX_RE,
    NAME_STEM_SUFFIXES,
    NEXTJS_TASK_RE,
    PLAN_MAX_PER_PREFIX,
    PLAN_MUST_LOAD_CAP,
    PROCESS_GUIDANCE_HINT,
    RATE_LIMIT_RE,
    SELF_META_KEYS,
    SELF_SKILL_NAMES,
    SELF_TASK_RE,
    SHORT_TOKEN_ALLOWLIST,
    SIZE_TIER_RANK,
    SKILL_AUTHORING_KEYS,
    SKILL_AUTHORING_RE,
    STACK_GENERIC_TOKENS,
    STACK_NAME_TOKENS,
    STOPWORDS,
    STRUCTURAL_TASK_RE,
    VENDOR_FAMILIES,
    WEAK_TASK_TOKENS,
)
from .fingerprint import iter_workspace_ancestors
from .security import redact_path


def classify_size_tier(approx_tokens: int) -> str:
    if approx_tokens <= 800:
        return "compact"
    if approx_tokens <= 2200:
        return "medium"
    return "heavy"


def canonical_key(name: str) -> str:
    raw = name.strip().lower().replace("_", "-")
    plugin = ""
    bare = raw
    if ":" in raw:
        plugin, bare = raw.split(":", 1)
    changed = True
    while changed:
        changed = False
        for suf in ALIAS_SUFFIXES:
            if bare.endswith(suf):
                bare = bare[: -len(suf)]
                changed = True
                break
    if bare.startswith("skill-") and bare.endswith("-claude"):
        bare = bare[: -len("-claude")]
    if plugin and plugin not in ALIAS_PLUGIN_NAMESPACES:
        return f"{plugin}:{bare}"
    return bare


def diversity_key(name: str) -> str:
    if ":" in name:
        return name.split(":", 1)[0].strip().lower()
    key = canonical_key(name)
    first = key.split("-")[0]
    if first in VENDOR_FAMILIES:
        return first
    return key


def is_capped_diversity_key(name: str) -> bool:
    if ":" in name:
        return True
    return canonical_key(name).split("-")[0] in VENDOR_FAMILIES


def tokenize(text: str) -> set[str]:
    tokens: set[str] = set()
    for tok in re.findall(r"[a-z0-9][a-z0-9_-]{1,}", text.lower()):
        if tok in STOPWORDS:
            continue
        if len(tok) < 3 and tok not in SHORT_TOKEN_ALLOWLIST:
            continue
        tokens.add(tok)
    return tokens


def raw_words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9][a-z0-9_-]{1,}", text.lower()))


def keyword_matches(keyword: str, text: str) -> bool:
    """Whole-word/token-boundary match so short keywords (ui, ci, go) never false-match substrings."""
    kw = keyword.strip().lower()
    if not kw:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text) is not None


def strip_self_skill_mentions(task_text: str) -> str:
    """Drop product-name hits so slash-command reviews are not skill-authoring."""
    text = task_text or ""
    text = re.sub(r"/skill[-_]?orchestrator2?\b", " ", text, flags=re.IGNORECASE)
    return SELF_TASK_RE.sub(" ", text)


def is_review_authoring_task(task_text: str) -> bool:
    return bool(SKILL_AUTHORING_RE.search(strip_self_skill_mentions(task_text)))


def is_self_meta_task(task_text: str) -> bool:
    text = (task_text or "").strip()
    remainder = INVOKE_PREFIX_RE.sub("", text, count=1)
    haystack = remainder if remainder != text else text
    if not SELF_TASK_RE.search(haystack):
        return False
    tokens = tokenize(haystack) | raw_words(haystack)
    intent = expand_intent(INTENT_TOKENS.intersection(tokens))
    if intent & set(INTENT_OWNERS):
        return False
    return True


def weak_tokens_for_task(task_text: str) -> set[str]:
    weak = set(WEAK_TASK_TOKENS)
    if RATE_LIMIT_RE.search(task_text or ""):
        weak.discard("rate")
    if NEXTJS_TASK_RE.search(task_text or ""):
        weak.discard("next")
    if CODE_REVIEW_TASK_RE.search(task_text or "") and not is_review_authoring_task(task_text):
        weak.discard("review")
    return weak


def document_tokens(record: dict[str, Any]) -> set[str]:
    return tokenize(f"{record.get('name', '')} {record.get('description', '')}")


def compute_idf(records: list[dict[str, Any]]) -> dict[str, float]:
    n = max(1, len(records))
    df: dict[str, int] = {}
    for rec in records:
        for tok in document_tokens(rec):
            df[tok] = df.get(tok, 0) + 1
    return {tok: math.log((n + 1) / (count + 1)) + 1.0 for tok, count in df.items()}


def idf_weight(idf: dict[str, float] | None, tok: str) -> float:
    if idf and tok in idf:
        return idf[tok]
    return math.log(2.0) + 1.0


def collapse_by_canonical(
    records: list[dict[str, Any]],
    path_field: str = "skill_md",
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    best: dict[str, dict[str, Any]] = {}
    shadowed: list[dict[str, str]] = []
    for rec in records:
        key = canonical_key(rec.get("name", ""))
        prev = best.get(key)
        if prev is None:
            best[key] = rec
            continue
        rec_score = int(rec.get("relevance_score") or 0)
        prev_score = int(prev.get("relevance_score") or 0)
        rec_prec = int(rec.get("precedence") or 10**9)
        prev_prec = int(prev.get("precedence") or 10**9)
        take_new = (rec_score, -rec_prec) > (prev_score, -prev_prec)
        loser, winner = (prev, rec) if take_new else (rec, prev)
        best[key] = winner
        shadowed.append(
            {
                "name": str(loser.get("name", "")),
                "shadowed_scope": str(loser.get("scope", "")),
                "shadowed_path": str(loser.get(path_field, "")),
                "active_scope": str(winner.get("scope", "")),
                "reason": "alias",
            }
        )
    return list(best.values()), shadowed


def plan_sort_key(record: dict[str, Any]) -> tuple[int, int, int, str]:
    return (
        -int(record.get("relevance_score") or 0),
        SIZE_TIER_RANK.get(str(record.get("size_tier") or "medium"), 1),
        int(record.get("precedence") or 0),
        str(record.get("name") or ""),
    )


def extra_name_parts(name: str, task_tokens: set[str]) -> list[str]:
    bare = name.split(":")[-1].lower()
    extra: list[str] = []
    for part in [p for p in re.split(r"[-_:]+", bare) if p]:
        if part in task_tokens:
            continue
        if part in WEAK_TASK_TOKENS or part in GENERIC_NAME_FRAGMENTS:
            continue
        if part in GENERIC_NAME_QUALIFIERS or part in INTENT_TOKENS:
            continue
        extra.append(part)
    return extra


def expand_intent(intent: set[str]) -> set[str]:
    extra: set[str] = set()
    if intent & {"test", "tests"}:
        extra.update({"test", "tests", "pytest", "tdd", "unittest"})
    if intent & {"debug", "debugging", "crash", "traceback", "exception"}:
        extra.update({"debug", "debugging"})
    if intent & {"login", "auth", "authentication", "oauth", "oauth2", "jwt", "rbac"}:
        extra.update({"login", "auth", "authentication", "oauth", "jwt"})
    return intent | extra


def is_distinctive_name_stem(part: str, task_tok: str, weak: set[str] | None = None) -> bool:
    blocked = WEAK_TASK_TOKENS if weak is None else weak
    generic = GENERIC_NAME_FRAGMENTS
    if weak is not None:
        generic = GENERIC_NAME_FRAGMENTS - (WEAK_TASK_TOKENS - weak)
    if part in generic or task_tok in generic:
        return False
    if part in blocked or task_tok in blocked:
        return False
    if len(part) < 4 or len(task_tok) < 4:
        return False
    if part == task_tok:
        return True
    if part.startswith(task_tok) and part[len(task_tok):] in NAME_STEM_SUFFIXES:
        return True
    if task_tok.startswith(part) and task_tok[len(part):] in NAME_STEM_SUFFIXES:
        return True
    return False


def name_matches_intent(part: str, tok: str) -> bool:
    if part == tok:
        return True
    if tok in {"test", "tests"} and part in {"test", "tests", "testing", "tdd", "pytest", "unittest"}:
        return True
    if tok in {"debug", "debugging", "crash", "traceback", "exception"} and "debug" in part:
        return True
    if tok in {"login", "auth", "authentication", "oauth", "oauth2", "jwt", "rbac"} and part in {
        "login", "auth", "authentication", "oauth", "oauth2", "jwt", "signin", "sign-in", "security",
    }:
        if part == "security" and tok not in {"security", "audit"}:
            return False
        return True
    return is_distinctive_name_stem(part, tok)


def skill_intent_hits(record: dict[str, Any], intent: set[str]) -> list[str]:
    if not intent:
        return []
    bare = record.get("name", "").split(":")[-1].lower()
    parts = [part for part in re.split(r"[-_:]+", bare) if part]
    hits: list[str] = []
    for tok in sorted(intent):
        if any(name_matches_intent(part, tok) for part in parts):
            hits.append(tok)
            continue
        if keyword_matches(tok, bare):
            hits.append(tok)
    return hits


def apply_intent_owner_exclusivity(
    candidates: list[dict[str, Any]],
    task_text: str,
) -> list[dict[str, Any]]:
    task_tokens = tokenize(task_text) | raw_words(task_text)
    intent = expand_intent(INTENT_TOKENS.intersection(task_tokens))
    owner_keys = {INTENT_OWNERS[tok] for tok in intent if tok in INTENT_OWNERS}
    if not owner_keys:
        return candidates
    intent_group = [c for c in candidates if skill_intent_hits(c, intent)]
    rest = [c for c in candidates if c not in intent_group]
    specific: list[dict[str, Any]] = []
    owners: list[dict[str, Any]] = []
    for rec in intent_group:
        key = canonical_key(rec["name"])
        name_parts = [p for p in re.split(r"[-_:]+", rec["name"].split(":")[-1].lower()) if p]
        distinctive = [
            p
            for p in name_parts
            if p in task_tokens and p not in INTENT_TOKENS and p not in WEAK_TASK_TOKENS
        ]
        if distinctive:
            specific.append(rec)
        elif key in owner_keys:
            owners.append(rec)
    if specific:
        chosen = specific
    elif owners:
        chosen = owners
    else:
        return candidates
    chosen_keys = {canonical_key(item["name"]) for item in chosen}
    rest_keys = {canonical_key(item["name"]) for item in rest}
    keep = chosen_keys | rest_keys
    return [rec for rec in candidates if canonical_key(rec["name"]) in keep]


def topic_cluster_key(name: str, task_tokens: set[str]) -> str | None:
    parts = [p for p in re.split(r"[-_:]+", name.split(":")[-1].lower()) if p]
    if task_tokens & {"security", "audit", "authentication", "jwt"} and any(
        p in {"security", "audit", "scan", "auth"} for p in parts
    ):
        return "security"
    for tok in ("debug", "test", "auth"):
        if tok in task_tokens and tok in parts:
            return tok
        if tok == "test" and "tests" in task_tokens and "test" in parts:
            return "test"
    return None


def apply_topic_cluster_cap(
    records: list[dict[str, Any]],
    task_text: str,
    cap: int = CLUSTER_CAP,
) -> list[dict[str, Any]]:
    task_tokens = tokenize(task_text) | raw_words(task_text)
    groups: dict[str, list[dict[str, Any]]] = {}
    ungrouped: list[dict[str, Any]] = []
    for rec in records:
        key = topic_cluster_key(rec["name"], task_tokens)
        if key:
            groups.setdefault(key, []).append(rec)
        else:
            ungrouped.append(rec)
    kept: list[dict[str, Any]] = list(ungrouped)
    for key, items in groups.items():
        ranked = sorted(items, key=plan_sort_key)
        picked: list[dict[str, Any]] = []
        if key == "security":
            scan = next((i for i in ranked if "scan" in canonical_key(i["name"])), None)
            guide = next(
                (
                    i
                    for i in ranked
                    if any(tag in canonical_key(i["name"]) for tag in ("practices", "hardening", "best", "auth"))
                ),
                None,
            )
            if scan:
                picked.append(scan)
            if guide and canonical_key(guide["name"]) not in {canonical_key(p["name"]) for p in picked}:
                picked.append(guide)
        for item in ranked:
            if len(picked) >= cap:
                break
            if canonical_key(item["name"]) in {canonical_key(p["name"]) for p in picked}:
                continue
            picked.append(item)
        kept.extend(picked[:cap])
    keep_keys = {canonical_key(item["name"]) for item in kept}
    return [rec for rec in records if canonical_key(rec["name"]) in keep_keys]


def required_stack_tokens(task_text: str) -> set[str]:
    return STACK_NAME_TOKENS.intersection(tokenize(task_text) | raw_words(task_text))


def name_has_stack_token(name: str, required: set[str]) -> bool:
    hay = canonical_key(name)
    return any(tok in hay.split("-") or tok in hay for tok in required)


def apply_stack_name_filter(
    records: list[dict[str, Any]],
    task_text: str,
) -> list[dict[str, Any]]:
    required = required_stack_tokens(task_text)
    if not required:
        return records
    filtered = [rec for rec in records if name_has_stack_token(rec["name"], required)]
    return filtered or records


def load_bundles(skill_root: Path, project_dir: Path, repo_root: Path | None = None) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    candidates: list[Path] = [skill_root / "bundles.json"]
    for _, folder in reversed(iter_workspace_ancestors(project_dir, repo_root)):
        candidates.append(folder / ".agents" / "bundles.json")

    for path in candidates:
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            bundles = payload.get("bundles", {})
            if isinstance(bundles, dict):
                merged.update(bundles)
        except (OSError, json.JSONDecodeError):
            continue
    return merged


def match_bundles(
    bundles: dict[str, Any],
    detected_stack: dict[str, list[str]],
    task_text: str,
) -> list[dict[str, Any]]:
    task_lower = task_text.lower()
    stack_keys = set(detected_stack.keys())
    matched: list[dict[str, Any]] = []

    for name, cfg in bundles.items():
        if not isinstance(cfg, dict):
            continue
        reasons: list[str] = []
        stack_hits = sorted(stack_keys.intersection(set(cfg.get("stack_signals", []))))
        specific_stack_hits = [item for item in stack_hits if item not in GENERIC_STACKS]
        if specific_stack_hits:
            reasons.append(f"stack:{','.join(specific_stack_hits)}")
        elif stack_hits:
            reasons.append(f"stack-generic:{','.join(stack_hits)}")

        kw_hits = [
            kw
            for kw in cfg.get("task_keywords", [])
            if keyword_matches(str(kw), task_lower)
        ]
        if kw_hits:
            reasons.append(f"task:{','.join(kw_hits[:4])}")

        min_kw = 2 if name == "security-review" else 1
        language_only = bool(stack_hits) and not specific_stack_hits
        if specific_stack_hits or (language_only and kw_hits) or len(kw_hits) >= min_kw:
            matched.append(
                {
                    "name": name,
                    "boost": int(cfg.get("boost", 3)),
                    "skill_keywords": [str(k).lower() for k in cfg.get("skill_keywords", [])],
                    "verification_gates": cfg.get("verification_gates", []),
                    "reasons": reasons,
                }
            )
    return matched


def score_skill(
    record: dict[str, Any],
    task_tokens: set[str],
    detected_stack: dict[str, list[str]],
    active_bundles: list[dict[str, Any]],
    task_text: str = "",
    idf: dict[str, float] | None = None,
) -> tuple[int, list[str]]:
    haystack_text = f"{record['name']} {record['description']}".lower()
    haystack_tokens = tokenize(haystack_text)
    score = 0
    reasons: list[str] = []
    task_lower = task_text.lower()
    bare_name = record["name"].split(":")[-1].strip().lower()
    weak = weak_tokens_for_task(task_text)

    strong_task_tokens = {tok for tok in task_tokens if tok not in weak}
    exact_name = bool(
        bare_name
        and (
            bare_name in task_tokens
            or (len(bare_name) >= 3 and keyword_matches(bare_name, task_lower))
        )
    )
    if exact_name:
        if bare_name in weak and strong_task_tokens:
            score += 4
            reasons.append(f"weak-name:{bare_name}")
        else:
            score += 20
            reasons.append(f"name-match:{bare_name}")
    else:
        name_parts = [part for part in re.split(r"[-_:]+", bare_name) if part]
        name_token_hits = sorted(
            {
                part
                for part in name_parts
                if part in task_tokens
                and part not in weak
                and part not in GENERIC_NAME_FRAGMENTS
            }
        )
        if name_token_hits:
            score += min(12, len(name_token_hits) * 6)
            reasons.append(f"name-token:{','.join(name_token_hits[:4])}")
        else:
            stems = sorted(
                {
                    part
                    for part in name_parts
                    for tt in task_tokens
                    if is_distinctive_name_stem(part, tt, weak)
                }
            )
            if stems:
                score += 10
                reasons.append(f"name-stem:{','.join(stems[:4])}")

    direct_task_hits: list[str] = []
    for tok in sorted(task_tokens.intersection(haystack_tokens)):
        if tok in weak:
            continue
        direct_task_hits.append(tok)
    if direct_task_hits:
        points = min(12, int(round(sum(3 * idf_weight(idf, tok) for tok in direct_task_hits))))
        score += points
        reasons.append(f"task-match:{','.join(direct_task_hits[:5])}")

    stack_tokens: set[str] = set()
    for key in detected_stack.keys():
        if key in GENERIC_STACKS:
            continue
        stack_tokens.update(part for part in key.split("_") if len(part) >= 2)
    stack_hits = sorted(tok for tok in stack_tokens if keyword_matches(tok, haystack_text))
    if stack_hits:
        score += min(8, len(stack_hits) * 2)
        reasons.append(f"stack-match:{','.join(stack_hits[:4])}")

    for bundle in active_bundles:
        kw_hits = [
            kw
            for kw in bundle["skill_keywords"]
            if keyword_matches(kw, haystack_text)
            and (kw in task_tokens or any(is_distinctive_name_stem(kw, tt, weak) for tt in task_tokens))
        ]
        if kw_hits:
            score += bundle["boost"]
            reasons.append(f"bundle:{bundle['name']}")

    intent_hits = skill_intent_hits(
        record,
        expand_intent(INTENT_TOKENS.intersection(task_tokens | raw_words(task_text))),
    )
    if intent_hits:
        score += 10
        reasons.append(f"intent:{','.join(intent_hits[:4])}")
        owner = canonical_key(record["name"])
        if any(INTENT_OWNERS.get(hit) == owner for hit in intent_hits):
            score += 12
            reasons.append("intent-owner")

    key = canonical_key(record["name"])
    if is_review_authoring_task(task_text):
        if key in SKILL_AUTHORING_KEYS:
            score += 12
            reasons.append("phrase:skill-authoring")
    elif is_self_meta_task(task_text) and key in SELF_META_KEYS:
        score += 12
        reasons.append("phrase:self-meta")
    elif (
        CODE_REVIEW_TASK_RE.search(task_text or "")
        and key not in SKILL_AUTHORING_KEYS
        and any(part in {"review", "reviewer", "reviews"} for part in re.split(r"[-_:]+", bare_name) if part)
    ):
        score += 12
        reasons.append("phrase:code-review")

    extra_parts = extra_name_parts(record["name"], task_tokens)
    review_task = bool(CODE_REVIEW_TASK_RE.search(task_text or "")) and not is_review_authoring_task(task_text)
    if review_task:
        extra_parts = [part for part in extra_parts if part not in {"agent", "code"}]
    else:
        extra_parts = [part for part in extra_parts if part in DOMAIN_NAME_MARKERS]
    if extra_parts and score > 0:
        penalty = 10 * len(extra_parts)
        score = max(0, score - penalty)
        reasons.append(f"specific-penalty:{','.join(extra_parts[:4])}")

    if str(record.get("scope", "")).startswith("workspace") and score > 0:
        score += 3
        reasons.append("workspace-scoped")

    return score, reasons


def classify_phase(record: dict[str, Any]) -> str:
    hay = f"{record.get('name', '')} {record.get('description', '')}".lower()
    if any(tok in hay for tok in ("debug", "test", "review", "security", "lint", "audit", "verify", "qa", "fix-ci")):
        return "verify"
    if any(tok in hay for tok in ("architect", "architecture", "design", "spec", "schema", "adr")):
        return "architecture"
    return "implement"


def plugin_prefix(name: str) -> str:
    if ":" in name:
        return name.split(":", 1)[0]
    return name.split("-", 1)[0]


def _distinctive_reason_parts(item: str) -> list[str]:
    parts = [part for part in item.split(":", 1)[-1].split(",") if part]
    return [part for part in parts if part not in STACK_GENERIC_TOKENS]


def why_is_strong(why: list[str]) -> bool:
    joined = " ".join(why)
    if any(
        tag in joined
        for tag in (
            "name-match:",
            "name-stem:",
            "intent:",
            "phrase:skill-authoring",
            "phrase:self-meta",
            "phrase:code-review",
        )
    ):
        return True
    for item in why:
        if item.startswith("name-token:") and _distinctive_reason_parts(item):
            return True
        if item.startswith("task-match:") and len(_distinctive_reason_parts(item)) >= 2:
            return True
    return False


def _eligible_for_must(record: dict[str, Any], required: set[str]) -> bool:
    why = record.get("matched_reasons") or []
    if any(str(item).startswith("specific-penalty:") for item in why):
        if not (required and name_has_stack_token(record["name"], required)):
            return False
    return True


def select_plan(
    skills: list[dict[str, Any]],
    task_text: str = "",
    agents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    collapsed, _alias = collapse_by_canonical(skills)
    collapsed.sort(key=plan_sort_key)
    candidates: list[dict[str, Any]] = []
    for record in collapsed:
        score = int(record.get("relevance_score") or 0)
        if score < 10:
            continue
        why = record.get("matched_reasons") or []
        if not why_is_strong(why):
            continue
        candidates.append(record)

    candidates = apply_intent_owner_exclusivity(candidates, task_text)
    candidates = apply_topic_cluster_cap(candidates, task_text)
    candidates = apply_stack_name_filter(candidates, task_text)

    required = required_stack_tokens(task_text)
    task_tokens_all = tokenize(task_text) | raw_words(task_text)
    task_vendors = VENDOR_FAMILIES.intersection(task_tokens_all)
    per_vendor_cap = 1 if len(task_vendors) >= 2 else PLAN_MAX_PER_PREFIX

    must: list[dict[str, Any]] = []
    must_keys: set[str] = set()
    prefix_counts: dict[str, int] = {}

    if len(required) >= 2:
        for tok in sorted(required):
            if len(must) >= PLAN_MUST_LOAD_CAP:
                break
            rep = next(
                (
                    rec
                    for rec in candidates
                    if canonical_key(rec["name"]) not in must_keys
                    and name_has_stack_token(rec["name"], {tok})
                    and _eligible_for_must(rec, required)
                ),
                None,
            )
            if rep is None:
                continue
            if is_capped_diversity_key(rep["name"]):
                dkey = diversity_key(rep["name"])
                if prefix_counts.get(dkey, 0) >= per_vendor_cap:
                    continue
                prefix_counts[dkey] = prefix_counts.get(dkey, 0) + 1
            must.append(rep)
            must_keys.add(canonical_key(rep["name"]))

    top = int(candidates[0].get("relevance_score") or 0) if candidates else 0
    floor = max(10, int(0.6 * top)) if candidates else 10
    for record in candidates:
        if len(must) >= PLAN_MUST_LOAD_CAP:
            break
        ckey = canonical_key(record["name"])
        if ckey in must_keys:
            continue
        score = int(record.get("relevance_score") or 0)
        if score < floor:
            break
        if not _eligible_for_must(record, required):
            continue
        if is_capped_diversity_key(record["name"]):
            dkey = diversity_key(record["name"])
            if prefix_counts.get(dkey, 0) >= per_vendor_cap:
                continue
            prefix_counts[dkey] = prefix_counts.get(dkey, 0) + 1
        must.append(record)
        must_keys.add(ckey)

    must.sort(key=plan_sort_key)

    used = {canonical_key(item["name"]) for item in must}
    seen_phases = {classify_phase(item) for item in must}
    phase_load: list[dict[str, Any]] = []
    for record in candidates:
        if canonical_key(record["name"]) in used:
            continue
        phase = classify_phase(record)
        if phase in seen_phases:
            continue
        phase_load.append(record)
        seen_phases.add(phase)
        if len(phase_load) >= 3:
            break

    recommended_agents: list[dict[str, Any]] = []
    for agent in agents or []:
        ascore = int(agent.get("relevance_score") or 0)
        if ascore < 10:
            continue
        recommended_agents.append(
            {
                "name": agent["name"],
                "agent_md": agent.get("agent_md"),
                "score": ascore,
                "model": agent.get("model", ""),
                "why": (agent.get("matched_reasons") or [])[:4],
            }
        )
        if len(recommended_agents) >= 3:
            break

    def as_plan_entry(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": record["name"],
            "skill_md": record.get("skill_md"),
            "phase": classify_phase(record),
            "score": record.get("relevance_score", 0),
            "why": record.get("matched_reasons") or [],
            "trust": record.get("trust") or "",
            "security_flags": list(record.get("security_flags") or []),
        }

    is_structural = bool(STRUCTURAL_TASK_RE.search(task_text or ""))
    tier_hint = "2" if is_structural else "1"
    gap = len(must) == 0

    return {
        "tier_hint": tier_hint,
        "must_load": [as_plan_entry(item) for item in must],
        "phase_load": [as_plan_entry(item) for item in phase_load],
        "recommended_agents": recommended_agents,
        "do_not_load": sorted(SELF_SKILL_NAMES),
        "gap": gap,
        "process_guidance": PROCESS_GUIDANCE_HINT if (gap or is_structural) else None,
    }


def _high_signal_flags(flags: list[Any] | None) -> bool:
    for flag in flags or []:
        text = str(flag)
        if any(signal in text for signal in HIGH_SIGNAL_SECURITY_FLAGS):
            return True
    return False


def emit_load_list(
    skills: list[dict[str, Any]],
    task_text: str = "",
    agents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    plan = select_plan(skills, task_text=task_text, agents=agents)
    paths = [
        {
            "name": item["name"],
            "canonical": canonical_key(item["name"]),
            "skill_md": item.get("skill_md") or "",
            "score": item.get("score", 0),
            "why": (item.get("why") or [])[:4],
            "trust": item.get("trust") or "",
            "security_flags": list(item.get("security_flags") or []),
        }
        for item in plan["must_load"]
    ]
    gap = bool(plan["gap"])
    out: dict[str, Any] = {
        "schema": COMPACT_SCHEMA_VERSION,
        "gap": gap,
        "hint": GAP_HINT if gap else None,
        "paths": paths,
    }
    if plan.get("recommended_agents"):
        out["agents"] = plan["recommended_agents"]
    if plan.get("process_guidance"):
        out["process_guidance"] = plan["process_guidance"]
    return out


def compact_payload(
    payload: dict[str, Any],
    full_catalog: bool = False,
    home_dir: Path | None = None,
    task_text: str = "",
) -> dict[str, Any]:
    proj = payload["project"]
    env = payload["environment"]
    cat = payload["catalog"]
    home = home_dir or Path.home()
    project_root = Path(proj.get("project_root") or proj.get("root") or ".")

    raw_mcp = env.get("mcp_servers") or {}
    if isinstance(raw_mcp, dict) and raw_mcp.get("source") == "config_files":
        mcp_names = [str(n) for n in (raw_mcp.get("names") or [])]
    elif isinstance(raw_mcp, dict):
        mcp_names = sorted(
            {
                str(name)
                for vals in raw_mcp.values()
                if isinstance(vals, list)
                for name in vals
            }
        )
    elif isinstance(raw_mcp, list):
        mcp_names = sorted(str(x) for x in raw_mcp)
    else:
        mcp_names = []
    mcp_out = {"source": "config_files", "names": mcp_names}

    compact_skills: list[dict[str, Any]] = []
    for s in cat["skills"]:
        entry: dict[str, Any] = {
            "name": s["name"],
            "score": s["relevance_score"],
            "scope": s["scope"],
            "trust": s["trust"],
            "tokens": s["approx_tokens"],
            "size_tier": s["size_tier"],
            "desc": (s["description"][:137] + "...") if len(s["description"]) > 140 else s["description"],
            "skill_md": redact_path(s["skill_md"], home, project_root),
        }
        if s.get("matched_reasons"):
            entry["reasons"] = s["matched_reasons"]
        if s.get("scripts"):
            entry["scripts"] = s["scripts"]
        if s["security_flags"]:
            entry["security_flags"] = s["security_flags"]
        compact_skills.append(entry)

    skill_total = len(compact_skills)
    flagged_omitted = 0
    if not full_catalog:
        scored = [s for s in compact_skills if int(s.get("score") or 0) > 0]
        pruned = scored[:COMPACT_SKILL_CAP]
        kept_names = {item["name"] for item in pruned}
        telemetry_skill_count = len(pruned)
        flagged_omitted = sum(
            1
            for s in compact_skills
            if s.get("security_flags") and s["name"] not in kept_names
        )
        compact_skills = []

    compact_agents: list[dict[str, Any]] = []
    for a in cat.get("agents", []):
        entry = {
            "name": a["name"],
            "score": a["relevance_score"],
            "scope": a["scope"],
            "trust": a["trust"],
            "desc": (a["description"][:137] + "...") if len(a["description"]) > 140 else a["description"],
            "agent_md": redact_path(a["agent_md"], home, project_root),
        }
        if a.get("model"):
            entry["model"] = a["model"]
        if a.get("security_flags"):
            entry["security_flags"] = a["security_flags"]
        compact_agents.append(entry)

    agent_total = len(compact_agents)
    telemetry_agent_count = agent_total
    if not full_catalog:
        telemetry_agent_count = len([a for a in compact_agents if int(a.get("score") or 0) > 0][:COMPACT_AGENT_CAP])
        compact_agents = []

    plan = select_plan(cat.get("skills") or [], task_text=task_text, agents=cat.get("agents") or [])
    for bucket in ("must_load", "phase_load"):
        for item in plan[bucket]:
            if item.get("skill_md"):
                item["skill_md"] = redact_path(str(item["skill_md"]), home, project_root)
    for agent in plan.get("recommended_agents") or []:
        if agent.get("agent_md"):
            agent["agent_md"] = redact_path(str(agent["agent_md"]), home, project_root)

    security_alerts: list[dict[str, Any]] = []
    seen_alert_names: set[str] = set()
    for bucket in ("must_load", "phase_load"):
        for item in plan[bucket]:
            flags = list(item.get("security_flags") or [])
            if not _high_signal_flags(flags):
                continue
            name = item["name"]
            if name in seen_alert_names:
                continue
            seen_alert_names.add(name)
            security_alerts.append(
                {
                    "name": name,
                    "flags": flags,
                    "skill_md": str(item.get("skill_md") or ""),
                    "trust": item.get("trust") or "",
                }
            )

    if full_catalog:
        emitted_skill_count = len(compact_skills)
        emitted_agent_count = len(compact_agents)
    else:
        emitted_skill_count = telemetry_skill_count
        emitted_agent_count = telemetry_agent_count

    return {
        "schema": COMPACT_SCHEMA_VERSION,
        "project": {
            "root": proj["project_root"],
            "repo_root": proj["git"].get("repo_root"),
            "mode": proj["mode"],
            "stack": sorted(proj["detected_stack"].keys()),
            "git_branch": proj["git"].get("branch"),
            "dirty_count": proj["git"].get("dirty_count", 0),
            "is_worktree": proj["git"].get("is_worktree", False),
        },
        "environment": {
            "platform": env["platform"],
            "available_clis": env["available_clis"],
            "mcp_servers": mcp_out,
        },
        "mcp_servers": mcp_out,
        "security_alerts": security_alerts,
        "plan": plan,
        "catalog": {
            "skill_count": emitted_skill_count,
            "skill_total": skill_total,
            "flagged_omitted": flagged_omitted,
            "security_alerts": security_alerts,
            "agent_count": emitted_agent_count,
            "agent_total": agent_total,
            "active_bundles": [b["name"] for b in cat["active_bundles"]],
            "shadowed_count": len(cat["shadowed_duplicates"]),
            "ignored_count": len(cat["ignored_skills"]),
            "skills": compact_skills,
            "agents": compact_agents,
        },
    }
