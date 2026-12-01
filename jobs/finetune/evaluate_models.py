"""Evaluate Base 1.5B vs Fine-tuned 1.5B vs Hosted model on validation split (M10t).

Computes all Guide §6.2 comparison metrics:
- MAE
- Within-1 share (|pred - gold| <= 1)
- Valid-JSON rate
- Real evidence_ids rate
- Latency (ms)
- Estimated cost per 100 calls (USD)
And automatically extracts concrete failure cases where fine-tuning did not help.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.scorer.src.prompting import parse_and_validate_score

DEFAULT_VAL_PATH = _REPO_ROOT / "jobs" / "finetune" / "data" / "val.jsonl"


@dataclass(frozen=True)
class ModelPrediction:
    example_id: str
    dimension: str
    gold_score: float
    raw_output: str
    allowed_evidence_ids: list[str]
    rubric_version: str
    latency_ms: float
    model_name: str
    cost_usd: float = 0.0


def evaluate_predictions(
    predictions: list[ModelPrediction],
    model_label: str,
) -> dict[str, Any]:
    """Compute exact Guide §6.2 metrics and per-example diagnostics."""
    total = max(1, len(predictions))
    abs_errors: list[float] = []
    within_1 = 0
    valid_json_count = 0
    real_evidence_count = 0
    per_example: dict[str, dict[str, Any]] = {}

    for pred in predictions:
        allowed = set(pred.allowed_evidence_ids)
        parsed_score: float | None = None
        is_valid_json = False
        has_real_evidence = False
        err_msg = ""

        try:
            validated = parse_and_validate_score(
                raw_text=pred.raw_output,
                dimension=pred.dimension,  # type: ignore[arg-type]
                allowed_evidence_ids=allowed,
                rubric_version=pred.rubric_version,
                model_name=pred.model_name,
            )
            parsed_score = validated.score
            is_valid_json = True
            has_real_evidence = True
        except ValueError as exc:
            err_msg = str(exc)
            # Check partial flags separately (valid JSON even if cited ID was hallucinated)
            try:
                raw_obj = json.loads(pred.raw_output.strip())
                if isinstance(raw_obj, dict) and "score" in raw_obj:
                    is_valid_json = True
                    parsed_score = float(raw_obj["score"])
                    cited = [str(x) for x in (raw_obj.get("evidence_ids") or [])]
                    has_real_evidence = bool(cited) and all(c in allowed for c in cited)
            except (json.JSONDecodeError, TypeError, ValueError):
                pass

        if is_valid_json:
            valid_json_count += 1
        if has_real_evidence:
            real_evidence_count += 1

        ae: float | None = None
        if parsed_score is not None:
            ae = abs(parsed_score - pred.gold_score)
            abs_errors.append(ae)
            if ae <= 1.0:
                within_1 += 1

        per_example[pred.example_id] = {
            "dimension": pred.dimension,
            "gold": pred.gold_score,
            "pred": parsed_score,
            "abs_error": ae,
            "valid_json": is_valid_json,
            "real_evidence": has_real_evidence,
            "error": err_msg,
        }

    mean_mae = round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else 5.0
    mean_latency = round(sum(p.latency_ms for p in predictions) / total, 2)
    total_cost_100 = round((sum(p.cost_usd for p in predictions) / total) * 100.0, 4)

    return {
        "model": model_label,
        "examples": len(predictions),
        "mae": mean_mae,
        "within_1_share": round(within_1 / total, 4),
        "valid_json_rate": round(valid_json_count / total, 4),
        "real_evidence_rate": round(real_evidence_count / total, 4),
        "mean_latency_ms": mean_latency,
        "cost_per_100_usd": total_cost_100,
        "per_example": per_example,
    }


def find_failure_cases(
    finetuned_report: dict[str, Any],
    hosted_report: dict[str, Any],
    base_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Identify cases where fine-tuning did NOT help (or lost to hosted / base)."""
    ft_ex = finetuned_report["per_example"]
    ho_ex = hosted_report["per_example"]
    base_ex = (base_report or {}).get("per_example", {})

    failures: list[dict[str, Any]] = []
    for eid, ft in ft_ex.items():
        ho = ho_ex.get(eid)
        bs = base_ex.get(eid)
        ft_err = ft["abs_error"] if ft["abs_error"] is not None else 5.0
        ho_err = ho["abs_error"] if (ho and ho["abs_error"] is not None) else 5.0
        bs_err = bs["abs_error"] if (bs and bs["abs_error"] is not None) else 5.0

        worse_than_hosted = (ft_err > ho_err + 0.5) or (not ft["valid_json"] and ho and ho["valid_json"])
        no_gain_over_base = bs is not None and ft_err >= bs_err and ft_err >= 1.5
        if worse_than_hosted or no_gain_over_base:
            failures.append(
                {
                    "example_id": eid,
                    "dimension": ft["dimension"],
                    "gold": ft["gold"],
                    "base_pred": bs["pred"] if bs else None,
                    "finetuned_pred": ft["pred"],
                    "hosted_pred": ho["pred"] if ho else None,
                    "finetuned_error": ft["error"] or f"abs_err={ft_err}",
                }
            )
    return failures


def format_markdown_table(reports: list[dict[str, Any]]) -> str:
    header = (
        "| Model | Examples | MAE | Within-1 Share | Valid-JSON Rate | Real Evidence Rate | Latency (ms) | Cost / 100 calls |\n"
        "|---|---|---|---|---|---|---|---|"
    )
    rows = [
        f"| {r['model']} | {r['examples']} | {r['mae']:.3f} | {r['within_1_share']:.1%} | "
        f"{r['valid_json_rate']:.1%} | {r['real_evidence_rate']:.1%} | "
        f"{r['mean_latency_ms']:.1f} | ${r['cost_per_100_usd']:.4f} |"
        for r in reports
    ]
    return "\n".join([header, *rows])


async def _call_chat_endpoint(
    client: httpx.AsyncClient,
    url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
) -> tuple[str, float]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    t0 = time.perf_counter()
    resp = await client.post(
        url,
        headers=headers,
        json={"model": model, "messages": messages[:2], "temperature": 0.1},
    )
    resp.raise_for_status()
    latency_ms = (time.perf_counter() - t0) * 1000.0
    data = resp.json()
    content = str(data["choices"][0]["message"]["content"])
    return content, latency_ms


async def run_live_comparison(
    val_path: Path,
    base_url: str,
    base_model: str,
    ft_url: str,
    ft_model: str,
    hosted_url: str,
    hosted_model: str,
    hosted_key: str,
    limit: int = 0,
) -> dict[str, Any]:
    rows = [json.loads(line) for line in val_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if limit > 0:
        rows = rows[:limit]

    targets = [
        ("Base 1.5B", base_url, "", base_model, 0.0),
        ("Fine-tuned 1.5B (QLoRA)", ft_url, "", ft_model, 0.0),
        ("Hosted LLM", hosted_url, hosted_key, hosted_model, 0.0008),
    ]
    reports: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=45.0) as client:
        for label, url, key, model, unit_cost in targets:
            preds: list[ModelPrediction] = []
            for row in rows:
                try:
                    raw, lat = await _call_chat_endpoint(client, url, key, model, row["messages"])
                except httpx.HTTPError as exc:
                    raw, lat = f"ERROR: {exc}", 0.0
                preds.append(
                    ModelPrediction(
                        example_id=row["example_id"],
                        dimension=row["dimension"],
                        gold_score=float(row["gold"]["score"]),
                        raw_output=raw,
                        allowed_evidence_ids=list(row["allowed_evidence_ids"]),
                        rubric_version=row["rubric_version"],
                        latency_ms=lat,
                        model_name=model,
                        cost_usd=unit_cost,
                    )
                )
            reports.append(evaluate_predictions(preds, label))

    failures = find_failure_cases(reports[1], reports[2], reports[0])
    return {
        "markdown_table": format_markdown_table(reports),
        "reports": [{k: v for k, v in r.items() if k != "per_example"} for r in reports],
        "failure_cases": failures[:5],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Base vs Fine-tuned vs Hosted scorer models")
    parser.add_argument("--val-file", type=Path, default=DEFAULT_VAL_PATH)
    parser.add_argument("--base-url", default=os.getenv("BASE_MODEL_URL", "http://localhost:11434/v1/chat/completions"))
    parser.add_argument("--base-model", default=os.getenv("BASE_MODEL_NAME", "qwen2.5:1.5b-instruct"))
    parser.add_argument("--ft-url", default=os.getenv("FT_MODEL_URL", "http://localhost:11434/v1/chat/completions"))
    parser.add_argument("--ft-model", default=os.getenv("FT_MODEL_NAME", "idea-scorer-1.5b"))
    parser.add_argument("--hosted-url", default=os.getenv("HOSTED_LLM_URL", "https://api.openai.com/v1/chat/completions"))
    parser.add_argument("--hosted-model", default=os.getenv("HOSTED_LLM_MODEL", "gpt-4o-mini"))
    parser.add_argument("--hosted-key", default=os.getenv("HOSTED_LLM_API_KEY", ""))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--out", type=Path, default=_REPO_ROOT / "jobs" / "finetune" / "artifacts" / "eval_comparison.json")
    args = parser.parse_args()

    result = asyncio.run(
        run_live_comparison(
            val_path=args.val_file,
            base_url=args.base_url,
            base_model=args.base_model,
            ft_url=args.ft_url,
            ft_model=args.ft_model,
            hosted_url=args.hosted_url,
            hosted_model=args.hosted_model,
            hosted_key=args.hosted_key,
            limit=args.limit,
        )
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(result["markdown_table"])
    print("\nFailure cases sample:")
    print(json.dumps(result["failure_cases"], indent=2))


if __name__ == "__main__":
    main()
