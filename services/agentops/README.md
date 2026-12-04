# AgenticOps Service (M13)

Observability, budget enforcement, drift monitoring, and nightly evaluation harness for the Idea Validator multi-agent system.

## Starter Label Set

`fixtures/labeled_set_example.json` is a 5-item starter labeled set covering `clear_go`, `clear_no_go`, `borderline`, and `thin_evidence`. Both team members extend this dataset to 40+ examples for nightly regression gating.

## Running Tests

From `idea-generator/`:

```bash
pytest services/agentops -v
pytest jobs/evaluation -v
pytest services/agentops jobs/evaluation --cov=services/agentops/src --cov=jobs/evaluation --cov-report=term-missing
```

## Running Nightly Eval Locally

```bash
python jobs/evaluation/run_eval.py \
  --label-set fixtures/labeled_set_example.json \
  --out eval/results/smoke.json \
  --baseline config/eval_baseline.json
```

(The evaluation harness is also wired for Jenkins via `scripts/check_eval.sh`; on POSIX, `chmod +x scripts/check_eval.sh`.)

## Running Locally & Example Curl Calls

```bash
uvicorn services.agentops.src.main:app --host 0.0.0.0 --port 8013 --reload
```

```bash
# Append trace
curl -s -X POST http://localhost:8013/trace \
  -H "Content-Type: application/json" \
  -d '{"run_id":"run_1","step_id":1,"agent":"demand_pain","kind":"llm_call","tokens_in":120,"tokens_out":40,"cost_usd":0.001,"latency_ms":350,"retries":0,"cache_hit":false,"ts":"2026-12-04T12:00:00Z"}'

# Budget lifecycle
curl -s -X POST http://localhost:8013/budget/start -H "Content-Type: application/json" -d '{"run_id":"run_1"}'
curl -s -X POST http://localhost:8013/budget/record -H "Content-Type: application/json" -d '{"run_id":"run_1","tokens_in":120,"tokens_out":40,"cost_usd":0.001,"pages":1}'
curl -s -X POST http://localhost:8013/budget/check -H "Content-Type: application/json" -d '{"run_id":"run_1"}'
curl -s http://localhost:8013/budget/run_1/summary

# Replay, drift, dashboard, metrics
curl -s -X POST http://localhost:8013/replay -H "Content-Type: application/json" -d '{"run_id":"run_1"}'
curl -s "http://localhost:8013/drift-report?window_days=7"
curl -s http://localhost:8013/dashboard
curl -s http://localhost:8013/metrics
```
