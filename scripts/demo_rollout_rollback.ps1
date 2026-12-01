# Demonstrates RollingUpdate (maxUnavailable: 0) rollout and clean rollback (Screenshot evidence)
$ErrorActionPreference = "Stop"

$NS = "idea-validator"
Write-Host "=== Step 1: Current deployment image & revision history ==="
kubectl -n $NS rollout history deployment/kb

Write-Host "=== Step 2: Trigger rollout update (annotation + env bump) ==="
$ts = (Get-Date).ToString("o")
kubectl -n $NS set env deployment/kb ROLLOUT_DEMO="$ts"
kubectl -n $NS rollout status deployment/kb --timeout=120s
kubectl -n $NS rollout history deployment/kb

Write-Host "=== Step 3: Roll back cleanly with kubectl rollout undo ==="
kubectl -n $NS rollout undo deployment/kb
kubectl -n $NS rollout status deployment/kb --timeout=120s
kubectl -n $NS get pods -l app=kb
