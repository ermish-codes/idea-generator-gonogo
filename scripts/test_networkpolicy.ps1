$ErrorActionPreference = "Continue"

Write-Host "=== [TEST 1] Scouts external access — EXPECTED TO FAIL ===" -ForegroundColor Yellow
kubectl -n idea-validator exec deploy/scouts -- python -c "import urllib.request; print(urllib.request.urlopen('https://hacker-news.firebaseio.com/v0/topstories.json', timeout=5).status)"
$scoutsExit = $LASTEXITCODE

if ($scoutsExit -ne 0) {
    Write-Host "Scouts command failed; verify the cause before claiming NetworkPolicy blocked it." -ForegroundColor Yellow
} else {
    Write-Host "FAIL: Scouts reached the external API." -ForegroundColor Red
}

Write-Host ""
Write-Host "=== [TEST 2] Tools external access — EXPECTED TO SUCCEED ===" -ForegroundColor Yellow
kubectl -n idea-validator exec deploy/tools -- python -c "import urllib.request; r=urllib.request.urlopen('https://hacker-news.firebaseio.com/v0/topstories.json', timeout=8); print('M5 HTTP STATUS:', r.status)"
$toolsExit = $LASTEXITCODE

if ($toolsExit -eq 0) {
    Write-Host "Tools external request succeeded." -ForegroundColor Green
} else {
    Write-Host "FAIL: Tools could not reach the external API." -ForegroundColor Red
}

Write-Host ""
Write-Host "=== Active NetworkPolicies in idea-validator ==="
kubectl -n idea-validator get networkpolicy
