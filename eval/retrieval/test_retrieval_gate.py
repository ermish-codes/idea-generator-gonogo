"""CI retrieval regression gate for M6 Knowledge Base (fails if Recall@5 or MRR@5 drops)."""

from __future__ import annotations

import json
from pathlib import Path

from eval.retrieval.run_eval import BASELINE_PATH, QUERIES_PATH, run_all_modes


def test_retrieval_queries_count_at_least_20() -> None:
    queries = json.loads(Path(QUERIES_PATH).read_text(encoding="utf-8"))
    assert len(queries) >= 20


def test_hybrid_retrieval_meets_measured_baseline() -> None:
    baseline = json.loads(Path(BASELINE_PATH).read_text(encoding="utf-8"))
    results = run_all_modes()

    assert results["corpus_cards"] >= 1500
    assert results["hybrid"]["recall_at_5"] >= baseline["hybrid"]["recall_at_5"], (
        f"Hybrid recall@5 regressed: {results['hybrid']['recall_at_5']} < {baseline['hybrid']['recall_at_5']}"
    )
    assert results["hybrid"]["mrr_at_5"] >= baseline["hybrid"]["mrr_at_5"], (
        f"Hybrid MRR@5 regressed: {results['hybrid']['mrr_at_5']} < {baseline['hybrid']['mrr_at_5']}"
    )
    assert results["hybrid"]["precision_at_5"] >= baseline["hybrid"]["precision_at_5"], (
        f"Hybrid Precision@5 regressed: {results['hybrid']['precision_at_5']} < {baseline['hybrid']['precision_at_5']}"
    )
    assert results["hybrid"]["mrr_at_5"] >= results["hybrid_no_rerank"]["mrr_at_5"]
    assert results["hybrid"]["recall_at_5"] >= results["vector"]["recall_at_5"]
