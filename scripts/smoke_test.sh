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
    "import urllib.request; base='http://127.0.0.1:${port}'; endpoints=('/health','/ready'); [(lambda r: (r.close(), print('${svc}', path, 'OK')))(urllib.request.urlopen(base+path, timeout=5)) for path in endpoints]"
done

echo "[smoke] All deployed backend services passed health and readiness checks."