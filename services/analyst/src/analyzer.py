"""Clustering, monthly trend time-series, and gap extraction for M7 Analyst."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime

from schemas.idea_card import IdeaCard
from schemas.niche import Niche, NicheGap, NicheStats, TrendLabel

_NICHE_CATALOG: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "devtools": (
        "Developer Tools & CI",
        "CLIs, SDKs, testing, CI/CD, and local developer productivity tools.",
        ("devtools", "ci", "testing", "cli", "sdk", "git", "debug", "playwright", "pytest", "ide"),
    ),
    "cloud-k8s": (
        "Cloud, Docker & Kubernetes",
        "Container orchestration, Kubernetes policies, deployment pipelines, and infra observability.",
        ("kubernetes", "k8s", "docker", "helm", "networkpolicy", "terraform", "cloud", "observability"),
    ),
    "ai-agents": (
        "AI Agents, RAG & Fine-Tuning",
        "LLM agents, RAG retrieval, evaluation harnesses, and fine-tuned small models.",
        ("ai-agents", "ai-agent", "llm", "agent", "rag", "fine-tune", "lora", "embedding", "eval", "prompt"),
    ),
    "database": (
        "Databases & Schema Tooling",
        "Postgres, SQLite, migrations, vector databases, and query performance tools.",
        ("database", "postgres", "postgresql", "sqlite", "sql", "migration", "alembic", "qdrant"),
    ),
    "security": (
        "Security, Auth & Compliance",
        "Authentication, vulnerability scanning, RBAC, privacy, and guardrail tooling.",
        ("security", "auth", "rbac", "vulnerability", "trivy", "scan", "compliance", "privacy", "secret"),
    ),
    "fintech": (
        "FinTech, Billing & Invoicing",
        "Invoicing, VAT/tax workflows, expense tracking, and indie billing tools.",
        ("fintech", "invoice", "billing", "tax", "vat", "accounting", "expense", "payment"),
    ),
    "edtech": (
        "EdTech & Student Workflows",
        "Course projects, rubric graders, study assistants, and university lab tooling.",
        ("edtech", "student", "course", "university", "exam", "rubric", "grader", "study", "homework"),
    ),
    "productivity": (
        "Productivity & Team Workflow",
        "Notes, calendars, meeting summaries, async docs, and workflow automation.",
        ("productivity", "notes", "calendar", "meeting", "workflow", "automation", "email", "markdown"),
    ),
    "ecommerce": (
        "E-Commerce & Marketplaces",
        "Storefront plugins, checkout optimization, inventory, and seller analytics.",
        ("ecommerce", "shopify", "store", "checkout", "inventory", "seller", "marketplace"),
    ),
    "healthtech": (
        "HealthTech & Wellness",
        "Patient scheduling, habit tracking, fitness, sleep, and clinic tools.",
        ("healthtech", "clinic", "patient", "fitness", "sleep", "medical", "wellness"),
    ),
}

_PAIN_TERMS = (
    "pain",
    "slow",
    "missing",
    "manual",
    "broken",
    "hard",
    "lack",
    "waste",
    "frustrat",
    "struggl",
    "flaky",
    "expensive",
    "buggy",
    "complex",
    "tedious",
    "fail",
)

_WORD_RE = re.compile(r"[a-z0-9\-]{3,}")


@dataclass
class AnalysisOutput:
    niches: list[Niche]
    stats: list[NicheStats]
    gaps: list[NicheGap]


def _assign_niche_id(card: IdeaCard) -> str:
    text_lower = f"{card.name} {card.summary} {card.problem} {' '.join(card.niche_tags)}".lower()
    best_id = "general-saas"
    best_hits = 0
    for niche_id, (_name, _desc, keywords) in _NICHE_CATALOG.items():
        hits = sum(1 for kw in keywords if kw in text_lower)
        for tag in card.niche_tags:
            if tag.lower() == niche_id or tag.lower() in keywords:
                hits += 2
        if hits > best_hits:
            best_hits = hits
            best_id = niche_id
    return best_id


def _linear_slope(values: list[int]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(values))
    den = sum((i - x_mean) ** 2 for i in range(n))
    return round(num / den, 4) if den > 0 else 0.0


def _classify_trend(slope: float, size: int, total_launches: int) -> TrendLabel:
    launch_ratio = total_launches / max(1, size)
    if slope > 0.15:
        return "rising"
    if size >= 5 and launch_ratio >= 0.55 and slope <= 0.15:
        return "saturated"
    return "flat"


def analyze_cards(cards: list[IdeaCard], min_cluster_size: int = 2) -> AnalysisOutput:
    """Cluster IdeaCards into named niches, compute monthly time series, and extract gaps."""
    grouped: dict[str, list[IdeaCard]] = defaultdict(list)
    for card in cards:
        grouped[_assign_niche_id(card)].append(card)

    now = datetime.now(UTC)
    niches: list[Niche] = []
    all_stats: list[NicheStats] = []
    gaps: list[NicheGap] = []

    for niche_id, cluster in sorted(grouped.items(), key=lambda x: len(x[1]), reverse=True):
        if len(cluster) < min_cluster_size and niche_id != "general-saas":
            grouped["general-saas"].extend(cluster)
            continue

    # Rebuild after small-cluster fold
    final_groups: dict[str, list[IdeaCard]] = defaultdict(list)
    for card in cards:
        nid = _assign_niche_id(card)
        if len(grouped[nid]) < min_cluster_size and nid != "general-saas":
            nid = "general-saas"
        final_groups[nid].append(card)

    for niche_id, cluster in sorted(final_groups.items(), key=lambda x: len(x[1]), reverse=True):
        if not cluster:
            continue
        meta = _NICHE_CATALOG.get(
            niche_id,
            ("General SaaS & Utilities", "Cross-domain SaaS tools and micro-utilities.", ()),
        )
        tag_counts: Counter[str] = Counter()
        monthly_mentions: Counter[str] = Counter()
        monthly_launches: Counter[str] = Counter()
        pain_cards: list[IdeaCard] = []

        for c in cluster:
            for t in c.niche_tags:
                tag_counts[t] += 1
            ref_dt = c.published_at or c.fetched_at
            month_key = f"{ref_dt.year:04d}-{ref_dt.month:02d}"
            monthly_mentions[month_key] += 1
            if c.stage == "launched":
                monthly_launches[month_key] += 1

            lower_txt = f"{c.problem} {c.summary}".lower()
            if any(p in lower_txt for p in _PAIN_TERMS):
                pain_cards.append(c)

        months = sorted(monthly_mentions)
        series = [monthly_mentions[m] for m in months]
        slope = _linear_slope(series)
        total_launches = sum(monthly_launches.values())
        trend_label = _classify_trend(slope, len(cluster), total_launches)

        niches.append(
            Niche(
                id=niche_id,
                name=meta[0],
                description=meta[1],
                size=len(cluster),
                trend_slope=slope,
                trend_label=trend_label,
                top_tags=[t for t, _ in tag_counts.most_common(5)],
                updated_at=now,
            )
        )

        for m in months:
            all_stats.append(
                NicheStats(
                    niche_id=niche_id,
                    month=m,
                    launches=monthly_launches[m],
                    mentions=monthly_mentions[m],
                )
            )

        if pain_cards or trend_label == "rising":
            ev_cards = pain_cards[:5] if pain_cards else cluster[:3]
            evidence_ids = [f"{c.id}#c0" for c in ev_cards]
            samples = [c.problem[:180] for c in ev_cards[:3]]
            pain_ratio = len(pain_cards) / max(1, len(cluster))
            trend_bonus = 0.25 if trend_label == "rising" else (0.1 if trend_label == "flat" else 0.0)
            gap_score = round(min(1.0, 0.35 + 0.4 * pain_ratio + trend_bonus), 3)
            gap_digest = hashlib.sha256(niche_id.encode()).hexdigest()[:8]
            gaps.append(
                NicheGap(
                    gap_id=f"gap_{gap_digest}",
                    niche_id=niche_id,
                    niche_name=meta[0],
                    trend_label=trend_label,
                    problem_summary=(
                        f"{len(pain_cards)}/{len(cluster)} sources in {meta[0]} highlight "
                        f"unaddressed pain or manual workarounds ({trend_label} trend)."
                    ),
                    gap_score=gap_score,
                    evidence_ids=evidence_ids,
                    sample_complaints=samples,
                )
            )

    gaps.sort(key=lambda g: g.gap_score, reverse=True)
    return AnalysisOutput(niches=niches, stats=all_stats, gaps=gaps)
