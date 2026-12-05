# Creates a local kind cluster with Calico CNI (policy-enforcing plugin) + metrics-server,
# builds all Docker images tagged by SHA, loads them into kind, and applies k8s/ manifests.
$ErrorActionPreference = "Stop"

$CLUSTER_NAME = "idea-validator"
$SHA_TAG = (git rev-parse --short HEAD)
if (-not $SHA_TAG) { $SHA_TAG = "dev0001" }

Write-Host "==> Checking existing kind clusters..."
$clusters = kind get clusters
if ($clusters -notcontains $CLUSTER_NAME) {
    $kindCfg = @"
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
networking:
  disableDefaultCNI: true
  podSubnet: 192.168.0.0/16
nodes:
  - role: control-plane
    extraPortMappings:
      - containerPort: 30080
        hostPort: 8080
        protocol: TCP
"@
    $tmpCfg = [System.IO.Path]::GetTempFileName()
    Set-Content -Path $tmpCfg -Value $kindCfg -Encoding UTF8
    kind create cluster --name $CLUSTER_NAME --config $tmpCfg
    Remove-Item $tmpCfg -Force

    Write-Host "==> Installing Calico CNI (enforces Kubernetes NetworkPolicy)..."
    kubectl apply -f https://raw.githubusercontent.com/projectcalico/calico/v3.29.1/manifests/calico.yaml
    kubectl -n kube-system rollout status daemonset/calico-node --timeout=240s

    Write-Host "==> Installing metrics-server for kubectl top & HPA..."
    kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
    $patchFile = [System.IO.Path]::GetTempFileName()
    Set-Content -Path $patchFile -Value '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' -Encoding ASCII
    kubectl -n kube-system patch deployment metrics-server --type=json --patch-file $patchFile
    Remove-Item $patchFile -Force
}

Write-Host "==> Building Docker images with SHA tag: $SHA_TAG ..."
$pyServices = @("tools", "scouts", "kb", "analyst", "scorer", "verdict", "gateway")
foreach ($svc in $pyServices) {
    docker build -f "services/$svc/Dockerfile" -t "ghcr.io/ermish-codes/idea-validator-${svc}:$SHA_TAG" .
    kind load docker-image "ghcr.io/ermish-codes/idea-validator-${svc}:$SHA_TAG" --name $CLUSTER_NAME
}
docker build -f "jobs/ingestion/Dockerfile" -t "ghcr.io/ermish-codes/idea-validator-ingestion:$SHA_TAG" .
kind load docker-image "ghcr.io/ermish-codes/idea-validator-ingestion:$SHA_TAG" --name $CLUSTER_NAME

docker build -f "services/ui/Dockerfile" -t "ghcr.io/ermish-codes/idea-validator-ui:$SHA_TAG" ./services/ui
kind load docker-image "ghcr.io/ermish-codes/idea-validator-ui:$SHA_TAG" --name $CLUSTER_NAME

Write-Host "==> Applying core k8s manifests (namespace, configmaps, secrets, statefulsets)..."
kubectl apply -f k8s/00-namespace.yaml
kubectl apply -f k8s/01-configmaps.yaml
kubectl apply -f k8s/02-secrets.example.yaml
kubectl apply -f k8s/03-statefulsets.yaml

Write-Host "==> Waiting for postgres, redis, and qdrant StatefulSets to become Ready..."
foreach ($sts in @("postgres", "redis", "qdrant")) {
    kubectl -n idea-validator rollout status "statefulset/$sts" --timeout=180s
}

Write-Host "==> Applying SHA-tagged deployments, jobs/cronjobs, HPA/ingress, and NetworkPolicy..."
$tmpDeploy = [System.IO.Path]::GetTempFileName()
((Get-Content k8s/04-deployments.yaml -Raw) -replace ':(v0\.1\.0|v0\.1\.1|sha-[a-f0-9]+)', ":$SHA_TAG") | Set-Content -Path $tmpDeploy -Encoding UTF8
kubectl apply -f $tmpDeploy
Remove-Item $tmpDeploy -Force

kubectl -n idea-validator delete job kb-seed-job eval-job --ignore-not-found=true
$tmpJobs = [System.IO.Path]::GetTempFileName()
((Get-Content k8s/05-jobs-cronjobs.yaml -Raw) -replace ':(v0\.1\.0|v0\.1\.1|sha-[a-f0-9]+)', ":$SHA_TAG") | Set-Content -Path $tmpJobs -Encoding UTF8
kubectl apply -f $tmpJobs
Remove-Item $tmpJobs -Force

kubectl apply -f k8s/06-hpa-ingress.yaml
kubectl apply -f k8s/07-networkpolicy.yaml

Write-Host "==> Restarting deployments so loaded images are picked up..."
foreach ($svc in ($pyServices + @("ui"))) {
    kubectl -n idea-validator rollout restart "deployment/$svc"
}

Write-Host "==> Waiting for deployments..."
foreach ($svc in ($pyServices + @("ui"))) {
    kubectl -n idea-validator rollout status "deployment/$svc" --timeout=180s
}
kubectl -n idea-validator get pods -o wide
