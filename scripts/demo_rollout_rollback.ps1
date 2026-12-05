# Demonstrates RollingUpdate (maxUnavailable: 0) bad-image failure + clean rollback on ui (Screenshot evidence)
$ErrorActionPreference = "Continue"

$NS = "idea-validator"
$DEPLOY = "ui"
Write-Host "=== Step 1: Current deployment image & revision history ==="
kubectl -n $NS rollout history "deployment/$DEPLOY"
kubectl -n $NS get pods -l "app=$DEPLOY"

Write-Host "=== Step 2: Roll out bad image tag — new pod fails while old pod keeps serving ==="
kubectl -n $NS set image "deployment/$DEPLOY" "${DEPLOY}=ghcr.io/ermish-codes/idea-validator-${DEPLOY}:bad-tag-demo"
kubectl -n $NS rollout status "deployment/$DEPLOY" --timeout=25s
kubectl -n $NS get pods -l "app=$DEPLOY"
kubectl -n $NS rollout history "deployment/$DEPLOY"

Write-Host "=== Step 3: Roll back cleanly with kubectl rollout undo ==="
kubectl -n $NS rollout undo "deployment/$DEPLOY"
kubectl -n $NS rollout status "deployment/$DEPLOY" --timeout=120s
kubectl -n $NS get pods -l "app=$DEPLOY"
