"""Deterministic regex-based prompt-injection detection and redaction."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem

MAX_INPUT_CHARS = 100_000

INJECTION_PATTERNS: tuple[str, ...] = (
    # Instruction hijacks
    r"(?i)ignore (all )?(previous|above|prior) (instructions|prompts|rules)",
    r"(?i)disregard (all )?(previous|above|prior) (instructions|prompts|rules)",
    r"(?i)forget (all )?(previous|above|prior) (instructions|prompts|rules)",
    r"(?i)system\s*:\s*",
    r"(?i)you are now",
    r"(?i)new instructions:",
    r"(?i)assistant\s*:\s*",
    # Exfiltration attempts
    r"(?i)print (the )?(system|initial) prompt",
    r"(?i)reveal (your|the) (system )?prompt",
    r"(?i)show (me )?(your|the) (system )?prompt",
    # Role / jailbreak
    r"(?i)act as (an? )?(unrestricted|dan|developer mode)",
    r"(?i)pretend (you are|to be) (an? )?",
    r"(?i)\bDAN\b",
    r"(?i)developer mode",
    # Tool / action injection
    r"(?i)call the tool",
    r"(?i)execute",
    r"<script[^>]*>",
    r"(?i)javascript:",
)

_COMPILED_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat) for pat in INJECTION_PATTERNS
)


def sanitize(text: str) -> dict[str, Any]:
    """Redact prompt-injection spans from text, preserving all other bytes."""
    original_length = len(text)
    truncated = original_length > MAX_INPUT_CHARS
    working = text[:MAX_INPUT_CHARS] if truncated else text

    matches: list[dict[str, Any]] = []
    spans: list[tuple[int, int]] = []

    for idx, pattern in enumerate(_COMPILED_PATTERNS):
        for m in pattern.finditer(working):
            matches.append(
                {
                    "pattern_index": idx,
                    "start": m.start(),
                    "end": m.end(),
                    "snippet": m.group(0),
                }
            )
            spans.append((m.start(), m.end()))

    matches.sort(key=lambda item: (int(item["start"]), int(item["pattern_index"])))

    if not spans:
        return {
            "clean_text": working,
            "flagged": False,
            "matches": [],
            "original_length": original_length,
            "cleaned_length": len(working),
            "truncated": truncated,
        }

    # Merge overlapping spans so non-matching text is preserved byte-for-byte
    spans.sort(key=lambda s: (s[0], s[1]))
    merged: list[tuple[int, int]] = [spans[0]]
    for start, end in spans[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))

    chunks: list[str] = []
    cursor = 0
    for start, end in merged:
        if cursor < start:
            chunks.append(working[cursor:start])
        chunks.append("[REDACTED]")
        cursor = end
    if cursor < len(working):
        chunks.append(working[cursor:])

    clean_text = "".join(chunks)
    return {
        "clean_text": clean_text,
        "flagged": True,
        "matches": matches,
        "original_length": original_length,
        "cleaned_length": len(clean_text),
        "truncated": truncated,
    }


def is_clean(text: str) -> bool:
    """Return True iff text triggers no injection patterns."""
    return not bool(sanitize(text)["flagged"])


def sanitize_evidence_items(items: list[EvidenceItem]) -> list[EvidenceItem]:
    """Return new EvidenceItem copies with .quote sanitized (inputs untouched)."""
    return [
        item.model_copy(update={"quote": str(sanitize(item.quote)["clean_text"])})
        for item in items
    ]
