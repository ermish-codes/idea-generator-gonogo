"""Platform manifest & Dockerfile compliance tests for M14."""

from __future__ import annotations

from pathlib import Path

import yaml  # type: ignore[import-untyped]

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_kubernetes_manifests_valid_and_compliant() -> None:
    k8s_files = sorted((REPO_ROOT / "k8s").glob("*.yaml"))
    assert len(k8s_files) >= 7

    kinds_seen: set[str] = set()
    deployments_checked = 0
    for path in k8s_files:
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if not doc:
                continue
            assert "apiVersion" in doc
            assert "kind" in doc
            assert "metadata" in doc
            kind = doc["kind"]
            kinds_seen.add(kind)

            if kind == "Deployment":
                deployments_checked += 1
                name = doc["metadata"]["name"]
                strategy = doc["spec"]["strategy"]
                assert strategy["type"] == "RollingUpdate", f"{name} must use RollingUpdate"
                assert strategy["rollingUpdate"]["maxUnavailable"] == 0, f"{name} maxUnavailable must be 0"

                pod_sec = doc["spec"]["template"]["spec"].get("securityContext", {})
                assert pod_sec.get("runAsNonRoot") is True, f"{name} must set runAsNonRoot"

                for container in doc["spec"]["template"]["spec"]["containers"]:
                    assert ":latest" not in container["image"], f"{name} must not use :latest"
                    assert "requests" in container["resources"], f"{name} missing CPU/mem requests"
                    assert "limits" in container["resources"], f"{name} missing CPU/mem limits"
                    assert "readinessProbe" in container, f"{name} missing readinessProbe"
                    assert "livenessProbe" in container, f"{name} missing livenessProbe"

    assert deployments_checked >= 8
    for required_kind in (
        "Namespace",
        "ConfigMap",
        "StatefulSet",
        "Deployment",
        "Service",
        "Job",
        "CronJob",
        "HorizontalPodAutoscaler",
        "Ingress",
        "NetworkPolicy",
    ):
        assert required_kind in kinds_seen, f"Missing k8s kind: {required_kind}"


def test_networkpolicy_only_allows_tools_internet_egress() -> None:
    netpol_path = REPO_ROOT / "k8s" / "07-networkpolicy.yaml"
    docs = [d for d in yaml.safe_load_all(netpol_path.read_text(encoding="utf-8")) if d]
    egress_policies = [
        d for d in docs if "Egress" in d["spec"].get("policyTypes", []) and d["metadata"]["name"] != "allow-dns-egress"
    ]
    internet_policies = [
        d
        for d in egress_policies
        if any(
            "ipBlock" in peer and peer["ipBlock"].get("cidr") == "0.0.0.0/0"
            for rule in d["spec"].get("egress", [])
            for peer in rule.get("to", [])
        )
    ]
    assert len(internet_policies) == 1
    assert internet_policies[0]["spec"]["podSelector"]["matchLabels"] == {"app": "tools"}


def test_docker_compose_and_dockerfiles_non_root() -> None:
    compose = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    for req in ("postgres", "redis", "qdrant", "tools", "scouts", "kb", "analyst", "scorer", "verdict", "gateway", "ui"):
        assert req in services, f"docker-compose missing {req}"

    dockerfiles = list(REPO_ROOT.glob("services/*/Dockerfile")) + list(REPO_ROOT.glob("jobs/*/Dockerfile"))
    assert len(dockerfiles) >= 6
    for df in dockerfiles:
        txt = df.read_text(encoding="utf-8")
        assert "AS builder" in txt, f"{df} must be multi-stage"
        assert "USER appuser" in txt, f"{df} must run as non-root appuser"


def test_github_actions_workflow_valid_and_has_required_gates() -> None:
    wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "pr-checks.yml").read_text(encoding="utf-8"))
    jobs = wf["jobs"]
    assert "lint-type-test-retrieval" in jobs
    assert "ui-component-tests" in jobs
    assert "k8s-manifest-validation" in jobs
    assert "docker-build-and-trivy" in jobs
    pytest_steps = "\n".join(str(s.get("run", "")) for s in jobs["lint-type-test-retrieval"]["steps"])
    assert "--import-mode=importlib" in pytest_steps


def test_jenkinsfile_covers_all_deployments_on_rollback_and_eval_script_clean() -> None:
    jf = (REPO_ROOT / "Jenkinsfile").read_text(encoding="utf-8")
    for svc in ("tools", "scouts", "kb", "analyst", "scorer", "verdict", "gateway", "ui"):
        assert svc in jf
    assert "rollout undo" in jf
    assert "check_eval.sh" in jf
    assert "smoke_test.sh" in jf
    assert "--import-mode=importlib" in jf

    check_eval = (REPO_ROOT / "scripts" / "check_eval.sh").read_text(encoding="utf-8")
    assert "delete job" in check_eval
    assert "REGRESSION DETECTED" in check_eval

    kb_df = (REPO_ROOT / "services" / "kb" / "Dockerfile").read_text(encoding="utf-8")
    assert "eval/retrieval/" in kb_df
    assert "data/snapshot/" in kb_df
