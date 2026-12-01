"""Deterministic text chunking and dense/semantic feature embeddings for M6."""

from __future__ import annotations

import hashlib
import math
import re

VECTOR_DIM = 256

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
        "in", "is", "it", "of", "on", "or", "that", "the", "to", "with", "this",
        "you", "your", "can", "into", "using", "used", "via", "about",
    }
)

# Lightweight domain synonym clusters so dense vectors capture semantic relatedness
# beyond exact token overlap (while BM25 captures exact product names).
_SEMANTIC_GROUPS: dict[str, tuple[str, ...]] = {
    "ci_testing": ("ci", "flake", "flaky", "pytest", "playwright", "test", "github", "actions", "pipeline", "build"),
    "database": ("postgres", "postgresql", "sqlite", "sql", "migration", "schema", "alembic", "query", "db"),
    "kubernetes": ("k8s", "kubernetes", "helm", "pod", "cluster", "networkpolicy", "container", "docker", "tail", "log"),
    "invoicing": ("invoice", "billing", "tax", "vat", "receipt", "accounting", "freelance", "payment", "expense"),
    "education": ("student", "course", "university", "exam", "rubric", "grader", "study", "homework", "math", "equation", "algebra"),
    "ai_llm": ("llm", "agent", "rag", "fine", "tune", "lora", "embedding", "eval", "prompt", "llmops", "mcp", "coding"),
    "security": ("auth", "rbac", "vulnerability", "trivy", "scan", "compliance", "privacy", "injection", "secret", "malicious", "ssh"),
    "observability": ("trace", "metrics", "prometheus", "grafana", "latency", "cost", "log", "monitoring", "inspector", "tracker"),
    "developer_ux": ("cli", "sdk", "api", "openapi", "diff", "changelog", "docs", "markdown", "workflow", "git", "repo", "repository"),
    "frontend_ui": ("react", "frontend", "ui", "component", "render", "node", "modules", "bundle", "dependency", "npm"),
    "productivity": ("meeting", "notes", "calendar", "pomodoro", "focus", "kanban", "email", "summary", "coworking"),
}

_TOKEN_TO_GROUP: dict[str, str] = {
    kw: grp for grp, kws in _SEMANTIC_GROUPS.items() for kw in kws
}


def _stem_token(tok: str) -> str:
    if len(tok) > 5 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("es") and not tok.endswith(("ses", "xes", "zes")):
        return tok[:-2]
    if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    if len(tok) > 6 and tok.endswith("ing"):
        return tok[:-3]
    return tok


def tokenize(text: str) -> list[str]:
    """Normalize text into clean lowercase alphanumeric tokens with light stemming."""
    raw = _TOKEN_RE.findall(text.lower())
    out: list[str] = []
    for tok in raw:
        if tok in _STOPWORDS:
            continue
        out.append(_stem_token(tok))
    return out


def chunk_card_text(card_id: str, text: str, max_chars: int = 360, overlap: int = 60) -> list[tuple[str, str]]:
    """Split card text into overlapping chunks while preserving card_id (`card_xxxx#cN`)."""
    cleaned = " ".join(text.split())
    if not cleaned:
        return [(f"{card_id}#c0", "")]
    if len(cleaned) <= max_chars:
        return [(f"{card_id}#c0", cleaned)]

    chunks: list[tuple[str, str]] = []
    start = 0
    idx = 0
    step = max(1, max_chars - overlap)
    while start < len(cleaned):
        end = min(len(cleaned), start + max_chars)
        snippet = cleaned[start:end].strip()
        if snippet:
            chunks.append((f"{card_id}#c{idx}", snippet))
            idx += 1
        if end >= len(cleaned):
            break
        start += step
    return chunks


def _hash_bucket(feature: str, dim: int = VECTOR_DIM) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    raw = int.from_bytes(digest, "little")
    bucket = raw % dim
    sign = 1.0 if ((raw >> 8) & 1) == 0 else -1.0
    return bucket, sign


def embed_text(text: str, dim: int = VECTOR_DIM) -> list[float]:
    """Compute a normalized 256-dim dense vector combining unigrams, char 3-grams, and semantic groups."""
    vec = [0.0] * dim
    tokens = tokenize(text)
    if not tokens:
        return vec

    for tok in tokens:
        idx, sign = _hash_bucket(f"w:{tok}", dim)
        vec[idx] += sign * 2.0

        grp = _TOKEN_TO_GROUP.get(tok)
        if grp:
            g_idx, g_sign = _hash_bucket(f"sem:{grp}", dim)
            vec[g_idx] += g_sign * 1.4

        # Character 3-grams for fuzzy subword similarity
        padded = f"<{tok}>"
        for i in range(max(0, len(padded) - 2)):
            c_idx, c_sign = _hash_bucket(f"c:{padded[i:i+3]}", dim)
            vec[c_idx] += c_sign * 0.20

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [v / norm for v in vec]
    return vec


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity for already-normalized vectors."""
    if len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True))
