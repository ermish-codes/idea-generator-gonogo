"""Apply recommended verdict tuning thresholds to config/verdict_config.yaml."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def _bump_weights_version(current: str) -> str:
    match = re.fullmatch(r"w(\d+)", str(current).strip())
    if match:
        return f"w{int(match.group(1)) + 1}"
    return "w3"


def apply_tuning(
    best_config_path: str | Path = "eval/tuning/best_config.json",
    config_path: str | Path = "config/verdict_config.yaml",
) -> str:
    """Update verdict_config.yaml thresholds and bump profile_weights_version.

    Never modifies the `weights` mapping. Returns the unified diff string.
    """
    best_path = Path(best_config_path)
    cfg_path = Path(config_path)

    best_payload: dict[str, Any] = json.loads(best_path.read_text(encoding="utf-8"))
    rec_changes: dict[str, Any] = (
        best_payload.get("recommendation", {}).get("config_changes", {})
    )
    best_section: dict[str, Any] = best_payload.get("best", {})

    new_t_go = rec_changes.get("thresholds.T_go", best_section.get("T_go"))
    new_t_no = rec_changes.get("thresholds.T_no", best_section.get("T_no"))
    new_floor = rec_changes.get("thresholds.floor", best_section.get("floor"))

    old_text = cfg_path.read_text(encoding="utf-8")
    cfg_data: dict[str, Any] = yaml.safe_load(old_text)
    if not isinstance(cfg_data, dict):
        raise TypeError(f"Expected mapping in {cfg_path}")

    thresholds = dict(cfg_data.get("thresholds", {}))
    if new_t_go is not None:
        thresholds["T_go"] = new_t_go
    if new_t_no is not None:
        thresholds["T_no"] = new_t_no
    if new_floor is not None:
        thresholds["floor"] = new_floor
    cfg_data["thresholds"] = thresholds

    old_version = str(cfg_data.get("profile_weights_version", "w2"))
    cfg_data["profile_weights_version"] = _bump_weights_version(old_version)

    new_text = yaml.safe_dump(cfg_data, sort_keys=False)
    cfg_path.write_text(new_text, encoding="utf-8")

    diff_lines = difflib.unified_diff(
        old_text.splitlines(keepends=True),
        new_text.splitlines(keepends=True),
        fromfile=f"a/{cfg_path.as_posix()}",
        tofile=f"b/{cfg_path.as_posix()}",
    )
    return "".join(diff_lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply tuned thresholds from best_config.json to verdict_config.yaml."
    )
    parser.add_argument("--best-config", default="eval/tuning/best_config.json")
    parser.add_argument("--config", default="config/verdict_config.yaml")
    args = parser.parse_args(argv)

    diff = apply_tuning(best_config_path=args.best_config, config_path=args.config)
    print(diff if diff else "No changes applied.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
