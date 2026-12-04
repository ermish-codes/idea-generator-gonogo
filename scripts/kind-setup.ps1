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
    kubectl -n kube-system patch deployment metrics-server --type='json' -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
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

Write-Host "==> Applying k8s manifests..."
kubectl apply -f k8s/00-namespace.yaml
kubectl apply -f k8s/01-configmaps.yaml
kubectl apply -f k8s/02-secrets.example.yaml
kubectl apply -f k8s/03-statefulsets.yaml
kubectl apply -f k8s/04-deployments.yaml
kubectl apply -f k8s/06-hpa-ingress.yaml
kubectl apply -f k8s/07-networkpolicy.yaml

foreach ($svc in ($pyServices + @("ui"))) {
    kubectl -n idea-validator set image "deployment/$svc" "${svc}=ghcr.io/ermish-codes/idea-validator-${svc}:$SHA_TAG"
}

Write-Host "==> Waiting for deployments..."
foreach ($svc in ($pyServices + @("ui"))) {
    kubectl -n idea-validator rollout status "deployment/$svc" --timeout=180s
}
kubectl -n idea-validator get pods -o wide
