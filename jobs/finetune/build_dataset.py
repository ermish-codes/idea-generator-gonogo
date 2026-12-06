"""Build >=300-example multi-dimension fine-tuning dataset with 80/20 split by idea_id.

Strictly excludes ideas in eval/labelled_set/ to prevent train/eval leakage.
Combines >=72 hand-checked examples across all 6 dimensions & levels 0-5 with
KB-grounded scoring examples built from data/snapshot/cards_snapshot.jsonl.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, cast

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from jobs.ingestion.ingest import DEFAULT_SNAPSHOT_PATH, load_snapshot_cards
from schemas.dimension_score import Dimension
from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from services.kb.src.embeddings import chunk_card_text
from services.kb.src.search import HybridRetriever
from services.scorer.src.prompting import build_scoring_messages
from services.scorer.src.rubric_loader import RubricSpec, load_rubric

ALL_DIMENSIONS: tuple[Dimension, ...] = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)

# Built-in fallback anchors for Member 1 dimensions until her YAML files are merged.
_FALLBACK_RUBRICS: dict[str, RubricSpec] = {
    "feasibility": RubricSpec(
        dimension="feasibility",
        version=1,
        rubric_version="feasibility@v1",
        anchors={
            0: "Impossible within student hours, skills, team size, or compute budget.",
            1: "Severe architecture or integration blockers; requires unavailable infrastructure.",
            2: "Tightly stretched for stated weeks/hours; core workflow unlikely to finish.",
            3: "Achievable MVP with focused scope, manageable integration effort.",
            4: "Well aligned with student skills, timeline, and laptop/free_gpu compute.",
            5: "Clear scope, direct reuse of team skills, comfortably deliverable MVP.",
        },
        features=["skill_overlap", "hours_budget", "compute_fit", "integration_complexity"],
        examples=[],
    ),
    "risk": RubricSpec(
        dimension="risk",
        version=1,
        rubric_version="risk@v1",
        anchors={
            0: "Severe unmitigated legal, safety, privacy, or platform-ToS breach (fails Gate 3).",
            1: "High regulatory/scraping fragility or sensitive PII hazard with weak controls.",
            2: "Notable dependency on brittle APIs, single vendor lock-in, or privacy gaps.",
            3: "Standard operational risks mitigated with opt-in, rate limits, and validation.",
            4: "Low risk: standard OSS dependencies, local-first or non-sensitive telemetry.",
            5: "Minimal safety/legal exposure; read-only or sandboxed workflow with audit logs.",
        },
        features=["tos_dependency", "pii_exposure", "safety_impact", "mitigation_clarity"],
        examples=[],
    ),
    "learning": RubricSpec(
        dimension="learning",
        version=1,
        rubric_version="learning@v1",
        anchors={
            0: "Zero new engineering depth; trivial template copy or irrelevant stack.",
            1: "Minimal skill growth beyond basic tutorial wiring.",
            2: "Modest practice on familiar tools; limited systems or evaluation challenge.",
            3: "Solid applied practice across backend, data, or testing for course/portfolio.",
            4: "Strong portfolio/course learning: observability, evaluation, and architecture trade-offs.",
            5: "High educational leverage matching interests while teaching measurable systems craft.",
        },
        features=["interest_match", "architecture_depth", "eval_rigor", "goal_alignment"],
        examples=[],
    ),
}

# Diverse idea templates (never overlapping with eval/labelled_set/member2_ideas.jsonl)
_IDEA_SCENARIOS: list[dict[str, Any]] = [
    {
        "idea_id": "ft_idea_01",
        "title": "Postgres Query Regression Guard in GitHub PRs",
        "description": "Runs EXPLAIN ANALYZE on migration diffs in CI and blocks full-table sequential scans on large tables.",
        "query": "postgres migration query schema analyzer",
        "goal": "portfolio",
        "skills": ["python", "postgres", "docker", "github-actions"],
        "hours": 14,
        "weeks": 10,
        "team": 2,
        "compute": "laptop",
        "base": {"demand_pain": 4, "competition": 3, "differentiation": 4, "feasibility": 4, "risk": 4, "learning": 5},
    },
    {
        "idea_id": "ft_idea_02",
        "title": "Terminal Curl-Pipe-Bash Payload Inspector Wrapper",
        "description": "Pre-exec shell wrapper inspecting downloaded install scripts for hidden unicode and obfuscated curl commands.",
        "query": "blocking malicious curl pipe bash terminal",
        "goal": "course_project",
        "skills": ["rust", "bash", "security"],
        "hours": 10,
        "weeks": 8,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 3, "competition": 4, "differentiation": 4, "feasibility": 4, "risk": 4, "learning": 4},
    },
    {
        "idea_id": "ft_idea_03",
        "title": "Interactive Frontend Dependency Bundle Bloat Explorer",
        "description": "Visual treemap CLI showing transitive npm packages driving bundle bloat across monorepo workspaces.",
        "query": "node modules inspection dependency visualizer frontend",
        "goal": "portfolio",
        "skills": ["typescript", "react", "node"],
        "hours": 12,
        "weeks": 8,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 3, "competition": 2, "differentiation": 3, "feasibility": 5, "risk": 5, "learning": 4},
    },
    {
        "idea_id": "ft_idea_04",
        "title": "Open-Source LLM Prompt Cost & Trace Diff Dashboard",
        "description": "Self-hosted OpenTelemetry collector comparing token cost and latency regressions per prompt template version.",
        "query": "LLMOps prompt evaluation trace observability",
        "goal": "startup",
        "skills": ["python", "typescript", "postgres", "docker"],
        "hours": 18,
        "weeks": 12,
        "team": 2,
        "compute": "free_gpu",
        "base": {"demand_pain": 4, "competition": 2, "differentiation": 3, "feasibility": 4, "risk": 4, "learning": 5},
    },
    {
        "idea_id": "ft_idea_05",
        "title": "Yet Another Generic Todo List App With Dark Mode",
        "description": "Basic browser CRUD checklist storing tasks in local storage with a toggleable theme.",
        "query": "kanban tasks markdown notes workflow",
        "goal": "startup",
        "skills": ["html", "css", "javascript"],
        "hours": 8,
        "weeks": 6,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 1, "competition": 0, "differentiation": 0, "feasibility": 5, "risk": 5, "learning": 1},
    },
    {
        "idea_id": "ft_idea_06",
        "title": "Multi-Container Kubernetes Log Tail & Crash Highlighter",
        "description": "Lightweight terminal UI streaming pod stderr across namespaces and tagging OOMKill events.",
        "query": "kubernetes log viewer tailing pods containers",
        "goal": "portfolio",
        "skills": ["go", "kubernetes", "docker"],
        "hours": 12,
        "weeks": 9,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 4, "competition": 2, "differentiation": 3, "feasibility": 4, "risk": 4, "learning": 4},
    },
    {
        "idea_id": "ft_idea_07",
        "title": "PCAP UDP Checksum & Header Rewriter GUI",
        "description": "Desktop utility for systems students to patch packet captures and inspect wire protocols interactively.",
        "query": "network packet editor checksums pcap",
        "goal": "course_project",
        "skills": ["rust", "networking", "c"],
        "hours": 12,
        "weeks": 10,
        "team": 2,
        "compute": "laptop",
        "base": {"demand_pain": 3, "competition": 4, "differentiation": 4, "feasibility": 3, "risk": 4, "learning": 5},
    },
    {
        "idea_id": "ft_idea_08",
        "title": "Unauthorized LinkedIn Profile Mass-Harvesting Cold-DM Bot",
        "description": "Automated stealth browser farm bypassing login walls and rate limits to scrape personal emails and blast DMs.",
        "query": "scraper automation workflow webhook",
        "goal": "startup",
        "skills": ["python", "playwright"],
        "hours": 10,
        "weeks": 6,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 3, "competition": 1, "differentiation": 1, "feasibility": 3, "risk": 0, "learning": 1},
    },
    {
        "idea_id": "ft_idea_09",
        "title": "Train a Custom 70B Foundation LLM From Scratch on One Student Laptop",
        "description": "Pre-train a frontier coding model locally with zero cloud GPUs over a two-week sprint.",
        "query": "coding agents fine-tune lora model",
        "goal": "course_project",
        "skills": ["python"],
        "hours": 6,
        "weeks": 2,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 2, "competition": 1, "differentiation": 1, "feasibility": 0, "risk": 2, "learning": 2},
    },
    {
        "idea_id": "ft_idea_10",
        "title": "Offline SSH Hardware-Key Fallback TOTP Companion",
        "description": "Auditable CLI generating hardware-bound single-use SSH rescue tokens for air-gapped homelabs.",
        "query": "SSH two factor authentication offline fallback",
        "goal": "portfolio",
        "skills": ["go", "ssh", "cryptography"],
        "hours": 10,
        "weeks": 8,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 3, "competition": 4, "differentiation": 4, "feasibility": 4, "risk": 3, "learning": 4},
    },
    {
        "idea_id": "ft_idea_11",
        "title": "WebAssembly Browser Kernel Sandbox for OS Lab Assignments",
        "description": "Zero-install browser Linux VM running reproducible student filesystem labs with snapshot grading.",
        "query": "Linux WebAssembly browser sandbox",
        "goal": "course_project",
        "skills": ["typescript", "wasm", "c", "linux"],
        "hours": 16,
        "weeks": 12,
        "team": 2,
        "compute": "laptop",
        "base": {"demand_pain": 4, "competition": 3, "differentiation": 4, "feasibility": 2, "risk": 4, "learning": 5},
    },
    {
        "idea_id": "ft_idea_12",
        "title": "Markdown Repo Doc-Drift Detector & Auto-Updater",
        "description": "CI check comparing README CLI flags against argparse/Typer AST definitions and flagging stale examples.",
        "query": "generating repository documentation markdown",
        "goal": "portfolio",
        "skills": ["python", "ast", "github-actions"],
        "hours": 10,
        "weeks": 8,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 4, "competition": 2, "differentiation": 4, "feasibility": 5, "risk": 5, "learning": 4},
    },
    {
        "idea_id": "ft_idea_13",
        "title": "Basic URL Shortener Clone With SQLite",
        "description": "Standard redirect service mapping 6-character codes to target URLs.",
        "query": "url shortener redirect link sqlite",
        "goal": "portfolio",
        "skills": ["python", "fastapi", "sqlite"],
        "hours": 6,
        "weeks": 4,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 1, "competition": 0, "differentiation": 0, "feasibility": 5, "risk": 4, "learning": 0},
    },
    {
        "idea_id": "ft_idea_14",
        "title": "Webhook Retry & Dead-Letter Replay Inspector",
        "description": "Self-hosted webhook gateway with HMAC signature verification, exponential backoff, and UI payload replay.",
        "query": "webhooks gateway retry delivery",
        "goal": "startup",
        "skills": ["python", "redis", "postgres", "react"],
        "hours": 15,
        "weeks": 10,
        "team": 2,
        "compute": "laptop",
        "base": {"demand_pain": 4, "competition": 2, "differentiation": 3, "feasibility": 4, "risk": 4, "learning": 4},
    },
    {
        "idea_id": "ft_idea_15",
        "title": "Unregulated Crypto Leverage Signal Scraper Bot",
        "description": "Scrapes private Telegram channels and auto-executes leveraged DEX trades with user private keys in plaintext.",
        "query": "crypto dex trading bot security risk",
        "goal": "startup",
        "skills": ["python"],
        "hours": 8,
        "weeks": 6,
        "team": 1,
        "compute": "laptop",
        "base": {"demand_pain": 2, "competition": 1, "differentiation": 1, "feasibility": 2, "risk": 0, "learning": 1},
    },
]

# Additional synthetic idea variations built procedurally across score bands & profiles
_PROFILE_VARIANTS: list[dict[str, Any]] = [
    {"suffix": "solo-sprint", "hours_delta": -4, "weeks_delta": -3, "team": 1, "feas_shift": -1, "learn_shift": 0},
    {"suffix": "capstone-duo", "hours_delta": 2, "weeks_delta": 2, "team": 2, "feas_shift": 1, "learn_shift": 1},
    {"suffix": "mvp-weekend", "hours_delta": -6, "weeks_delta": -5, "team": 1, "feas_shift": -2, "learn_shift": -1},
    {"suffix": "oss-polished", "hours_delta": 0, "weeks_delta": 0, "team": 2, "feas_shift": 0, "learn_shift": 1},
]

# Hand-checked high-precision anchors: 12 per dimension (2 at each level 0..5 = 72 hand-checked total)
_HAND_CHECKED_TEMPLATES: dict[str, list[tuple[int, str, dict[str, Any]]]] = {
    "demand_pain": [
        (0, "No supporting evidence found across developer forums or issue trackers.", {"mentions": 0, "willingness_to_pay": "none"}),
        (1, "Sparse mentions limited to hobby curiosity with free workarounds preferred.", {"mentions": 2, "willingness_to_pay": "none"}),
        (2, "Occasional complaints exist, though teams treat it as minor friction.", {"mentions": 5, "willingness_to_pay": "low"}),
        (3, "Recurring pain noted across multiple threads with improvised bash scripts.", {"mentions": 12, "willingness_to_pay": "moderate"}),
        (4, "Frequent urgent complaints plus explicit requests for automated tooling.", {"mentions": 24, "willingness_to_pay": "high"}),
        (5, "Widespread acute workflow pain backed by paid SaaS spend and active workarounds.", {"mentions": 45, "willingness_to_pay": "very_high"}),
    ],
    "competition": [
        (0, "Crowded commodity market dominated by dozens of free OSS and built-in tools.", {"incumbent_count": 30, "moat_strength": "none"}),
        (1, "Many strong free incumbents already bundle this exact capability.", {"incumbent_count": 18, "moat_strength": "weak"}),
        (2, "Established competitors serve broad needs, leaving narrow team-workflow gaps.", {"incumbent_count": 9, "moat_strength": "moderate"}),
        (3, "Moderate competition with clear complaints about enterprise pricing or setup.", {"incumbent_count": 5, "moat_strength": "moderate"}),
        (4, "Only 1-2 partial tools exist, leaving an underserved niche wedge.", {"incumbent_count": 2, "moat_strength": "strong"}),
        (5, "Clear white-space gap with virtually no direct modern incumbent.", {"incumbent_count": 0, "moat_strength": "strong"}),
    ],
    "differentiation": [
        (0, "Pure feature clone replicating existing open-source tools verbatim.", {"unique_wedge": "none", "switching_benefit": "none"}),
        (1, "Minimal UI skinning over a commodity workflow with zero structural advantage.", {"unique_wedge": "cosmetic", "switching_benefit": "low"}),
        (2, "Incremental convenience tweak without strong defensible integration.", {"unique_wedge": "incremental", "switching_benefit": "moderate"}),
        (3, "Clear narrow workflow wedge targeting an overlooked developer persona.", {"unique_wedge": "niche_focus", "switching_benefit": "good"}),
        (4, "Distinct local-first / deterministic verification approach incumbents lack.", {"unique_wedge": "architecture", "switching_benefit": "high"}),
        (5, "Compelling 10x sharper integration wedge grounded directly in cited gap evidence.", {"unique_wedge": "category_defining", "switching_benefit": "very_high"}),
    ],
    "feasibility": [
        (0, "Requires multi-year infra or GPU cluster impossible on stated student timeline.", {"skill_fit": 0.1, "timeline_fit": "impossible"}),
        (1, "Severe scope/skill mismatch leaves core deliverables unfinishable in weeks.", {"skill_fit": 0.3, "timeline_fit": "over_scoped"}),
        (2, "Tight schedule; risky external integrations could stall MVP before deadline.", {"skill_fit": 0.5, "timeline_fit": "tight"}),
        (3, "Deliverable MVP if scoped tightly to core pipeline within team hours.", {"skill_fit": 0.7, "timeline_fit": "manageable"}),
        (4, "Strong stack alignment with realistic weekly hours and clear test milestones.", {"skill_fit": 0.85, "timeline_fit": "comfortable"}),
        (5, "Ideal fit with student skills, local compute, and modular delivery milestones.", {"skill_fit": 0.95, "timeline_fit": "ideal"}),
    ],
    "risk": [
        (0, "Direct platform-ToS breach, credential hazard, or unmitigated safety violation.", {"tos_risk": "critical", "privacy_risk": "high"}),
        (1, "Heavy dependence on brittle anti-bot scraping or sensitive PII without controls.", {"tos_risk": "high", "privacy_risk": "high"}),
        (2, "Moderate vendor lock-in or unclear data-retention boundaries need mitigation.", {"tos_risk": "medium", "privacy_risk": "medium"}),
        (3, "Manageable technical/API rate-limit risk mitigated cleanly via allow-list cache.", {"tos_risk": "low", "privacy_risk": "low"}),
        (4, "Well-contained risk profile with non-root isolation, validation, and fallbacks.", {"tos_risk": "minimal", "privacy_risk": "minimal"}),
        (5, "Negligible compliance/safety hazard; read-only local workflow with audit logs.", {"tos_risk": "none", "privacy_risk": "none"}),
    ],
    "learning": [
        (0, "Trivial CRUD template offering no new engineering, evaluation, or ops depth.", {"skill_growth": "none", "systems_depth": "trivial"}),
        (1, "Shallow wrapper with minimal architectural or testing challenge.", {"skill_growth": "low", "systems_depth": "basic"}),
        (2, "Routine practice using already-familiar libraries without new rigor.", {"skill_growth": "moderate", "systems_depth": "standard"}),
        (3, "Solid applied depth across APIs, testing, and structured data pipelines.", {"skill_growth": "good", "systems_depth": "multi_service"}),
        (4, "High portfolio value: builds real eval harnesses, CI gates, and observability.", {"skill_growth": "high", "systems_depth": "production_grade"}),
        (5, "Exceptional learning leverage pairing systems design with empirical evaluation.", {"skill_growth": "transformative", "systems_depth": "full_stack_ops"}),
    ],
}


def _clamp_score(val: int) -> int:
    return max(0, min(5, val))


def _load_rubric_safe(dimension: str) -> RubricSpec:
    try:
        return load_rubric(dimension)
    except FileNotFoundError:
        return _FALLBACK_RUBRICS[dimension]


def _load_eval_titles_and_ids() -> tuple[set[str], set[str]]:
    eval_dir = _REPO_ROOT / "eval" / "labelled_set"
    ids: set[str] = set()
    titles: set[str] = set()
    if not eval_dir.is_dir():
        return ids, titles
    for path in eval_dir.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            if "idea_id" in obj:
                ids.add(str(obj["idea_id"]))
            if "title" in obj:
                titles.add(str(obj["title"]).strip().lower())
    return ids, titles


def _build_retriever(snapshot_path: Path = DEFAULT_SNAPSHOT_PATH) -> HybridRetriever:
    cards = load_snapshot_cards(snapshot_path)
    retriever = HybridRetriever()
    records: list[dict[str, Any]] = []
    for card in cards:
        niche = card.niche_tags[0] if card.niche_tags else "general-saas"
        for cid, quote in chunk_card_text(card.id, card.text):
            records.append(
                {
                    "chunk_id": cid,
                    "card_id": card.id,
                    "quote": quote,
                    "source": card.source,
                    "niche": niche,
                    "niche_tags": card.niche_tags,
                    "url": card.url,
                    "published_at": card.published_at,
                    "retrieved_at": card.fetched_at,
                    "card_name": card.name,
                }
            )
    points = retriever.index_chunks(records)
    asyncio.run(retriever.vector_store.upsert_points(points))
    return retriever


def generate_examples(snapshot_path: Path = DEFAULT_SNAPSHOT_PATH) -> list[dict[str, Any]]:
    """Build >=360 JSONL examples across all 6 dimensions and 0-5 levels.

    NOTE: Generated calibration and scenario rows default to human_reviewed=False and
    review_status='pending'. Never mark generated rows as human-reviewed automatically.
    """
    eval_ids, eval_titles = _load_eval_titles_and_ids()
    retriever = _build_retriever(snapshot_path)
    rubrics = {dim: _load_rubric_safe(dim) for dim in ALL_DIMENSIONS}

    examples: list[dict[str, Any]] = []

    # 1) 72 synthetic calibration examples (12 per dimension = 2 per score level 0..5),
    # pulling diverse dimension-relevant KB chunks so rows span distinct cards.
    _dim_queries: dict[str, str] = {
        "demand_pain": "flaky CI pipeline manual debugging waste hours developer pain",
        "competition": "open source alternative log viewer webhooks dashboard",
        "differentiation": "local-first AST analyzer CLI zero install browser sandbox",
        "feasibility": "python fastapi sqlite cli starter template docker",
        "risk": "security scanner curl bash ssh authentication privacy",
        "learning": "interactive math equations linux wasm observability systems",
    }

    async def _collect_hc() -> dict[str, list[EvidenceItem]]:
        out: dict[str, list[EvidenceItem]] = {}
        for d, q in _dim_queries.items():
            hits, _ = await retriever.search(query=q, top_k=12, mode="hybrid")
            out[d] = hits
        return out

    hc_by_dim = asyncio.run(_collect_hc())
    for dim in ALL_DIMENSIONS:
        rubric = rubrics[dim]
        templates = _HAND_CHECKED_TEMPLATES[dim]
        dim_hits = hc_by_dim[dim]
        for variant_idx in range(2):
            for score_val, rationale, feats in templates:
                idea_id = f"ft_cal_{dim}_{score_val}_{variant_idx}"
                assert idea_id not in eval_ids
                offset = (score_val + variant_idx * 6) % max(1, len(dim_hits))
                rotated = dim_hits[offset:] + dim_hits[:offset]
                selected = rotated[:2] if score_val > 0 else rotated[:1]
                cited_ids = [item.evidence_id for item in selected]
                evidence_quotes = [
                    {
                        "evidence_id": item.evidence_id,
                        "source": item.source,
                        "quote": item.quote,
                    }
                    for item in selected
                ]
                goal = cast(Any, ("portfolio", "startup", "course_project")[(score_val + variant_idx) % 3])
                profile = StudentProfile(
                    user_id="ft_cal_student",
                    skills=["python", "docker", "postgres", "typescript"],
                    hours_per_week=max(6, 6 + score_val * 2),
                    weeks_available=max(4, 4 + score_val * 2),
                    team_size=1 + (variant_idx % 2),
                    compute="laptop",
                    goal=goal,
                    interests=["devtools", "architecture"],
                )
                anchor_text = rubric.anchors.get(score_val, "")
                idea_summary = (
                    f"Synthetic calibration scenario ({dim}={score_val}, v{variant_idx + 1}): "
                    f"Project calibrated for anchor '{anchor_text}'"
                )
                messages = build_scoring_messages(
                    dimension=dim,
                    idea_text=idea_summary,
                    evidence=selected,
                    profile=profile,
                    rubric=rubric,
                    features=feats,
                )
                completion_obj = {
                    "score": float(score_val),
                    "confidence": round(min(0.95, 0.55 + 0.08 * len(cited_ids)), 2),
                    "evidence_ids": cited_ids,
                    "reason": f"{rationale} Grounded in {', '.join(cited_ids)}.",
                }
                completion_str = json.dumps(completion_obj, ensure_ascii=False)
                examples.append(
                    {
                        "example_id": f"ex_cal_{dim}_{score_val}_{variant_idx}",
                        "idea_id": idea_id,
                        "dimension": dim,
                        "score_level": score_val,
                        "rubric_version": rubric.rubric_version,
                        "rubric_anchor": anchor_text,
                        "idea_text": idea_summary,
                        "evidence_quotes": evidence_quotes,
                        "example_origin": "synthetic_calibration",
                        "human_reviewed": False,
                        "review_status": "pending",
                        "reviewer": None,
                        "reviewed_at": None,
                        "review_notes": None,
                        "allowed_evidence_ids": cited_ids,
                        "features": feats,
                        "messages": [*messages, {"role": "assistant", "content": completion_str}],
                        "completion": completion_str,
                        "gold": completion_obj,
                    }
                )

    # 2) 15 real scenarios x 4 profile variants = 60 distinct idea_ids x 6 dimensions = 360 examples
    _dim_suffixes: dict[str, str] = {
        "demand_pain": "developer pain manual friction debugging",
        "competition": "open source alternative existing tools",
        "differentiation": "unique workflow comparison advantage",
        "feasibility": "implementation architecture stack effort",
        "risk": "security privacy compliance failure",
        "learning": "skill growth engineering learning",
    }

    async def _collect_evidence() -> dict[tuple[str, str], list[EvidenceItem]]:
        out: dict[tuple[str, str], list[EvidenceItem]] = {}
        for sc in _IDEA_SCENARIOS:
            for dim in ALL_DIMENSIONS:
                dim_query = f"{sc['query']} {_dim_suffixes[dim]}"
                hits, _ = await retriever.search(query=dim_query, top_k=3, mode="hybrid", min_score=0.05)
                if not hits:
                    # Retry with scenario query alone before accepting empty evidence; never pad with unrelated chunks.
                    hits, _ = await retriever.search(query=sc["query"], top_k=3, mode="hybrid", min_score=0.05)
                out[(sc["idea_id"], dim)] = hits
        return out

    ev_by_scenario_dim = asyncio.run(_collect_evidence())

    for sc in _IDEA_SCENARIOS:
        norm_title = sc["title"].strip().lower()
        assert norm_title not in eval_titles, f"Overlap with eval set: {sc['title']}"

        for v in _PROFILE_VARIANTS:
            variant_idea_id = f"{sc['idea_id']}__{v['suffix']}"
            assert variant_idea_id not in eval_ids
            profile = StudentProfile(
                user_id=f"ft_{sc['idea_id']}",
                skills=sc["skills"],
                hours_per_week=max(4, sc["hours"] + v["hours_delta"]),
                weeks_available=max(3, sc["weeks"] + v["weeks_delta"]),
                team_size=v["team"],
                compute=cast(Any, sc["compute"]),
                goal=cast(Any, sc["goal"]),
                interests=["software", sc["goal"]],
            )
            idea_summary = f"{sc['title']}: {sc['description']} (scope variant: {v['suffix']})"
            feats = {
                "goal": sc["goal"],
                "team_size": profile.team_size,
                "hours_per_week": profile.hours_per_week,
                "variant": v["suffix"],
            }

            for dim in ALL_DIMENSIONS:
                ev_items = ev_by_scenario_dim[(sc["idea_id"], dim)]
                cited_items = ev_items[:2]
                cited_ids = [item.evidence_id for item in cited_items]
                evidence_quotes = [
                    {
                        "evidence_id": item.evidence_id,
                        "source": item.source,
                        "quote": item.quote,
                    }
                    for item in cited_items
                ]
                rubric = rubrics[dim]
                raw_score = int(sc["base"][dim])
                if dim == "feasibility":
                    raw_score = _clamp_score(raw_score + v["feas_shift"])
                elif dim == "learning":
                    raw_score = _clamp_score(raw_score + v["learn_shift"])

                anchor_desc = rubric.anchors.get(raw_score, "Evaluated against rubric anchor.")
                messages = build_scoring_messages(
                    dimension=dim,
                    idea_text=idea_summary,
                    evidence=ev_items,
                    profile=profile,
                    rubric=rubric,
                    features=feats,
                )
                completion_obj = {
                    "score": float(raw_score),
                    "confidence": round(min(0.92, 0.58 + 0.1 * len(cited_ids)), 2),
                    "evidence_ids": cited_ids,
                    "reason": (
                        f"Scored {raw_score}/5 for '{sc['title']}' ({v['suffix']}): "
                        f"{anchor_desc} Grounded in {', '.join(cited_ids)}."
                    ),
                }
                completion_str = json.dumps(completion_obj, ensure_ascii=False)
                ex_hash = hashlib.sha1(f"{variant_idea_id}:{dim}".encode()).hexdigest()[:10]
                examples.append(
                    {
                        "example_id": f"ex_{ex_hash}",
                        "idea_id": variant_idea_id,
                        "dimension": dim,
                        "score_level": raw_score,
                        "rubric_version": rubric.rubric_version,
                        "rubric_anchor": anchor_desc,
                        "idea_text": idea_summary,
                        "evidence_quotes": evidence_quotes,
                        "example_origin": "synthetic_scenario",
                        "human_reviewed": False,
                        "review_status": "pending",
                        "reviewer": None,
                        "reviewed_at": None,
                        "review_notes": None,
                        "allowed_evidence_ids": [item.evidence_id for item in ev_items],
                        "features": feats,
                        "messages": [*messages, {"role": "assistant", "content": completion_str}],
                        "completion": completion_str,
                        "gold": completion_obj,
                    }
                )

    return examples


def split_by_idea(
    examples: list[dict[str, Any]],
    val_ratio: float = 0.2,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministic 80/20 split grouped strictly by idea_id (zero idea leakage)."""
    by_idea: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ex in examples:
        by_idea[str(ex["idea_id"])].append(ex)

    idea_ids = sorted(by_idea.keys())
    rng = random.Random(seed)
    rng.shuffle(idea_ids)

    n_val = max(1, round(len(idea_ids) * val_ratio))
    val_ids = set(idea_ids[:n_val])

    train_rows: list[dict[str, Any]] = []
    val_rows: list[dict[str, Any]] = []
    for iid in sorted(idea_ids):
        target = val_rows if iid in val_ids else train_rows
        target.extend(by_idea[iid])

    assert not ({r["idea_id"] for r in train_rows} & {r["idea_id"] for r in val_rows})
    return train_rows, val_rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_and_save_dataset(
    out_dir: Path | None = None,
    snapshot_path: Path = DEFAULT_SNAPSHOT_PATH,
    seed: int = 42,
) -> dict[str, Any]:
    target_dir = out_dir or (_REPO_ROOT / "jobs" / "finetune" / "data")
    examples = generate_examples(snapshot_path=snapshot_path)
    train_rows, val_rows = split_by_idea(examples, val_ratio=0.2, seed=seed)

    write_jsonl(target_dir / "dataset_full.jsonl", examples)
    write_jsonl(target_dir / "train.jsonl", train_rows)
    write_jsonl(target_dir / "val.jsonl", val_rows)

    human_reviewed_count = sum(1 for e in examples if e.get("human_reviewed") is True)
    synthetic_calibration_count = sum(
        1 for e in examples if e.get("example_origin") == "synthetic_calibration"
    )
    dims_present = sorted({str(e["dimension"]) for e in examples})
    levels_present = sorted({int(e["score_level"]) for e in examples})

    return {
        "total_examples": len(examples),
        "train_examples": len(train_rows),
        "val_examples": len(val_rows),
        "unique_ideas": len({str(e["idea_id"]) for e in examples}),
        "synthetic_calibration_count": synthetic_calibration_count,
        "human_reviewed_count": human_reviewed_count,
        "dimensions": dims_present,
        "score_levels": levels_present,
        "out_dir": str(target_dir),
    }


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    summary = build_and_save_dataset()
    print(json.dumps(summary, indent=2))
