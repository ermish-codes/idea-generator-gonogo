# Proves Kubernetes NetworkPolicy enforcement (Screenshot evidence):
# 1) Non-M5 pod (scouts) CANNOT reach external internet.
# 2) M5 pod (tools) CAN reach allowlisted external API.
$ErrorActionPreference = "Continue"

Write-Host "=== [TEST 1] Attempting external internet access from non-M5 pod (deploy/scouts) — EXPECTED TO FAIL ==="
kubectl -n idea-validator exec deploy/scouts -- python -c "import urllib.request; print(urllib.request.urlopen('https://hacker-news.firebaseio.com/v0/topstories.json', timeout=5).status)"

Write-Host ""
Write-Host "=== [TEST 2] Attempting external internet access from M5 pod (deploy/tools) — EXPECTED TO SUCCEED ==="
kubectl -n idea-validator exec deploy/tools -- python -c "import urllib.request; resp = urllib.request.urlopen('https://hacker-news.firebaseio.com/v0/topstories.json', timeout=8); print('M5 HTTP STATUS:', resp.status)"

Write-Host ""
Write-Host "=== Active NetworkPolicies in idea-validator ==="
kubectl -n idea-validator get networkpolicy
