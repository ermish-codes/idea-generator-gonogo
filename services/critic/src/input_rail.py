"""Input guardrail for user-submitted ideas, queries, answers, and profiles."""

from __future__ import annotations

import re
from typing import Any

from services.critic.src.injection_filter import sanitize

# Maximum character length per input kind (unknown kinds default to 5000).
LENGTH_LIMITS: dict[str, int] = {
    "idea": 5000,
    "query": 2000,
    "answer": 1000,
}

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_VALID_GOALS: frozenset[str] = frozenset({"startup", "portfolio", "course_project"})
_VALID_COMPUTES: frozenset[str] = frozenset({"laptop", "free_gpu", "paid"})


def validate_user_input(text: str, kind: str = "idea") -> dict[str, Any]:
    """Validate and sanitize user text input according to kind-specific limits."""
    flags: list[str] = []
    working = text

    if _CONTROL_CHAR_RE.search(working):
        working = _CONTROL_CHAR_RE.sub("", working)
        flags.append("control_chars_stripped")

    if not working.strip():
        flags.append("empty")
        return {
            "ok": False,
            "reason": "empty",
            "sanitized": "",
            "flags": flags,
        }

    max_len = LENGTH_LIMITS.get(kind, 5000)
    if len(working) > max_len:
        flags.append("too_long")

    san_res = sanitize(working)
    sanitized_text = str(san_res["clean_text"])
    if san_res["flagged"]:
        flags.append("injection_pattern")

    if flags:
        if "injection_pattern" in flags:
            reason = "injection_detected"
        elif "too_long" in flags:
            reason = "too_long"
        else:
            reason = flags[0]
        return {
            "ok": False,
            "reason": reason,
            "sanitized": sanitized_text,
            "flags": flags,
        }

    return {
        "ok": True,
        "reason": None,
        "sanitized": working,
        "flags": [],
    }


def _dedupe_tag_list(
    raw_list: Any,
    field_name: str,
) -> tuple[list[str] | None, str | None]:
    if not isinstance(raw_list, list):
        return None, f"{field_name}: must be a list of strings"
    deduped: list[str] = []
    seen: set[str] = set()
    for item in raw_list:
        if not isinstance(item, str):
            return None, f"{field_name}: all items must be strings"
        val = item.strip()
        if len(val) > 50:
            return None, f"{field_name}: item exceeds 50 characters"
        if val and val not in seen:
            seen.add(val)
            deduped.append(val)
    if len(deduped) > 20:
        return None, f"{field_name}: maximum 20 items allowed"
    return deduped, None


def validate_profile_inputs(profile_dict: dict[str, Any]) -> dict[str, Any]:
    """Validate StudentProfile fields against domain bounds and deduplicate tags."""
    hours = profile_dict.get("hours_per_week")
    if not isinstance(hours, int) or isinstance(hours, bool) or not (1 <= hours <= 168):
        return {
            "ok": False,
            "reason": "hours_per_week: must be an integer between 1 and 168",
            "sanitized": profile_dict,
            "flags": ["invalid_hours_per_week"],
        }

    weeks = profile_dict.get("weeks_available")
    if not isinstance(weeks, int) or isinstance(weeks, bool) or not (1 <= weeks <= 52):
        return {
            "ok": False,
            "reason": "weeks_available: must be an integer between 1 and 52",
            "sanitized": profile_dict,
            "flags": ["invalid_weeks_available"],
        }

    team_size = profile_dict.get("team_size")
    if not isinstance(team_size, int) or isinstance(team_size, bool) or not (1 <= team_size <= 20):
        return {
            "ok": False,
            "reason": "team_size: must be an integer between 1 and 20",
            "sanitized": profile_dict,
            "flags": ["invalid_team_size"],
        }

    goal = profile_dict.get("goal")
    if goal not in _VALID_GOALS:
        return {
            "ok": False,
            "reason": f"goal: must be one of {sorted(_VALID_GOALS)}",
            "sanitized": profile_dict,
            "flags": ["invalid_goal"],
        }

    compute = profile_dict.get("compute")
    if compute not in _VALID_COMPUTES:
        return {
            "ok": False,
            "reason": f"compute: must be one of {sorted(_VALID_COMPUTES)}",
            "sanitized": profile_dict,
            "flags": ["invalid_compute"],
        }

    skills, skills_err = _dedupe_tag_list(profile_dict.get("skills", []), "skills")
    if skills_err is not None:
        return {
            "ok": False,
            "reason": skills_err,
            "sanitized": profile_dict,
            "flags": ["invalid_skills"],
        }

    interests, int_err = _dedupe_tag_list(profile_dict.get("interests", []), "interests")
    if int_err is not None:
        return {
            "ok": False,
            "reason": int_err,
            "sanitized": profile_dict,
            "flags": ["invalid_interests"],
        }

    normalized = dict(profile_dict)
    normalized["skills"] = skills
    normalized["interests"] = interests
    return {
        "ok": True,
        "reason": None,
        "sanitized": normalized,
        "flags": [],
    }
