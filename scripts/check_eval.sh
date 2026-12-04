#!/usr/bin/env bash
# Called by Jenkins after kubectl apply eval-job.yaml
# Waits for the eval Job to complete, then checks exit code
set -euo pipefail
JOB_NAME="${1:-eval-runner}"
NAMESPACE="${2:-idea-validator}"
echo "Waiting for job/$JOB_NAME in namespace $NAMESPACE..."
kubectl wait --for=condition=complete --timeout=900s "job/$JOB_NAME" -n "$NAMESPACE" || {
  echo "EVAL FAILED OR TIMED OUT"
  kubectl logs "job/$JOB_NAME" -n "$NAMESPACE" --tail=200
  exit 1
}
LOGS=$(kubectl logs "job/$JOB_NAME" -n "$NAMESPACE" --tail=100)
echo "$LOGS"
if echo "$LOGS" | grep -q "REGRESSION DETECTED"; then
  echo "NIGHTLY EVAL: REGRESSION — blocking promotion"
  exit 1
fi
echo "NIGHTLY EVAL: PASS"
