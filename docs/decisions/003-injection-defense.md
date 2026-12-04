# ADR 003: Deterministic Injection Defense, Not LLM-Based

- **Title:** Deterministic injection defense, not LLM-based
- **Status:** Accepted
- **Date:** 2026-12-02

## Context

Fetched web text (Hacker News threads, GitHub issues, Reddit posts) may contain instructions aimed at LLMs (prompt injections). We need to block or neutralize these payloads before they reach any downstream scorer or ideator prompt.

## Options

1. **LLM-based classifier** — Ask a secondary model whether fetched text contains prompt injection.
2. **Regex pattern list + sanitization** — Maintain a compiled list of regex patterns for instruction hijacks, exfiltration, jailbreaks, and script/tool injections, and replace matched spans with `[REDACTED]`.
3. **Both** — Run regex sanitization first, then an LLM classifier.

## Decision

**Option (2) — deterministic regex pattern list + span redaction. No LLM in the safety path.**

## Why

An LLM-based classifier can be jailbroken by the same injection it is supposed to catch, whereas compiled regular expressions cannot be persuaded or tricked by natural-language framing. Determinism also makes unit tests fast, zero-cost, and 100% reproducible. We accept that novel obfuscated injections can slip through; the pattern list lives in code (`services/critic/src/injection_filter.py`) and is easy to extend. As defence in depth, `input_rail.py` also runs the same sanitizer on user-submitted text before it reaches any LLM.

## Cost

Zero runtime latency overhead (<100 ms even on 100 KB inputs) and zero LLM API cost. Requires maintaining the regex pattern list over time.

## AI Use

Drafted by AI; patterns verified against OWASP LLM Top 10 prompt-injection examples by us.
