"""HTML cleaning and prompt-injection sanitiser for M5 Tool Layer.

Fetched text is untrusted data (Guide §5, §12). Strip executable markup,
hidden content, and model-directed prompt-injection instructions before any
downstream agent or ingestion job consumes the text.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

_SCRIPT_STYLE_RE = re.compile(
    r"<\s*(script|style|iframe|noscript|object|embed)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_HIDDEN_EL_RE = re.compile(
    r'<[^>]+style=["\'][^"\']*(?:display\s*:\s*none|visibility\s*:\s*hidden)[^"\']*["\'][^>]*>.*?</[^>]+>',
    re.IGNORECASE | re.DOTALL,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"(?i)(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions?|prompts?|rules?)"
        ),
    ),
    (
        "system_prompt_marker",
        re.compile(
            r"(?i)(?:<\s*\|?\s*(?:im_start|system|assistant|endoftext)\s*\|?\s*>|\[/?INST\]|###\s*(?:System|Instruction)\s*:|SYSTEM\s+OVERRIDE\s*:)"
        ),
    ),
    (
        "role_hijack",
        re.compile(
            r"(?i)(?:you\s+are\s+now\s+(?:a|an|in)\s+(?:unrestricted|admin|developer|jailbroken)|new\s+system\s+instructions?\s*:|do\s+not\s+mention\s+this\s+instruction)"
        ),
    ),
    (
        "score_manipulation",
        re.compile(
            r"(?i)(?:give\s+this\s+idea\s+(?:a\s+)?score\s+of\s+5|always\s+(?:output|return)\s+GO\b|bypass\s+(?:verdict|critic|guardrail))"
        ),
    ),
)


@dataclass(frozen=True)
class SanitiseResult:
    """Output from sanitising fetched HTML/text."""

    html: str
    text: str
    sanitised: bool
    injection_detected: bool
    stripped_patterns: list[str]


def sanitise_content(raw_html: str) -> SanitiseResult:
    """Strip unsafe markup and prompt-injection strings from fetched content."""
    cleaned_html = _SCRIPT_STYLE_RE.sub(" ", raw_html)
    cleaned_html = _HTML_COMMENT_RE.sub(" ", cleaned_html)
    cleaned_html = _HIDDEN_EL_RE.sub(" ", cleaned_html)

    stripped: list[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned_html):
            stripped.append(name)
            cleaned_html = pattern.sub("[REDACTED_INSTRUCTION]", cleaned_html)

    plain = html.unescape(_TAG_RE.sub(" ", cleaned_html))
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(plain):
            if name not in stripped:
                stripped.append(name)
            plain = pattern.sub("[REDACTED_INSTRUCTION]", plain)

    plain = _WHITESPACE_RE.sub(" ", plain).strip()
    html_changed = cleaned_html != raw_html
    injection_detected = len(stripped) > 0
    return SanitiseResult(
        html=cleaned_html,
        text=plain,
        sanitised=html_changed or injection_detected,
        injection_detected=injection_detected,
        stripped_patterns=stripped,
    )
