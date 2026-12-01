#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="${NAMESPACE:-idea-validator}"
echo "[eval] Running Kubernetes eval-job in namespace ${NAMESPACE}..."
kubectl -n "${NAMESPACE}" delete job eval-job --ignore-not-found=true
kubectl apply -f k8s/05-jobs-cronjobs.yaml
kubectl -n "${NAMESPACE}" wait --for=condition=complete job/eval-job --timeout=300s
kubectl -n "${NAMESPACE}" logs job/eval-job
echo "[eval] Evaluation job passed."
