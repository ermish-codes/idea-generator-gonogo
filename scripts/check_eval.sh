#!/usr/bin/env bash
set -euo pipefail

JOB_NAME="${1:-eval-job}"
NAMESPACE="${2:-idea-validator}"

echo "[eval] Refreshing Kubernetes job/$JOB_NAME in namespace $NAMESPACE..."
kubectl -n "$NAMESPACE" delete job "$JOB_NAME" --ignore-not-found=true
kubectl apply -f k8s/05-jobs-cronjobs.yaml

echo "[eval] Waiting for job/$JOB_NAME in namespace $NAMESPACE..."

kubectl -n "$NAMESPACE" wait \
  --for=condition=complete \
  "job/$JOB_NAME" \
  --timeout=900s || {
    echo "EVAL FAILED OR TIMED OUT"
    kubectl -n "$NAMESPACE" logs "job/$JOB_NAME" --tail=200
    exit 1
  }

LOGS=$(kubectl -n "$NAMESPACE" logs "job/$JOB_NAME" --tail=100)
echo "$LOGS"

if echo "$LOGS" | grep -q "REGRESSION DETECTED"; then
  echo "NIGHTLY EVAL: REGRESSION — blocking promotion"
  exit 1
fi

echo "NIGHTLY EVAL: PASS"
