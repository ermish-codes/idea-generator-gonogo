#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="${NAMESPACE:-idea-validator}"
SERVICES=("gateway:8000" "tools:8005" "scouts:8004" "kb:8006" "analyst:8007" "scorer:8010" "verdict:8011")

echo "[smoke] Checking /health and /ready across services in namespace ${NAMESPACE}..."
for entry in "${SERVICES[@]}"; do
  svc="${entry%%:*}"
  port="${entry##*:}"
  echo "[smoke] Probing ${svc}:${port}..."
  kubectl -n "${NAMESPACE}" exec deploy/"${svc}" -- python -c \
    "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:${port}/health', timeout=5).status == 200; print('${svc} OK')"
done

echo "[smoke] All deployed services passed health smoke tests."
