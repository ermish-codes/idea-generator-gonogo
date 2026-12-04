# ADR-003: Single Controlled Internet Exit (M5) & Calico NetworkPolicy Enforcement

- **Date:** 2026-12-01
- **Owner:** Member 2 (Uswa)
- **Status:** Accepted
- **Affected Modules:** M5 (`services/tools/`), M4 (`services/scouts/`), M14 (`k8s/07-networkpolicy.yaml`, `scripts/kind-setup.ps1`)

## Context
Autonomous Scout agents and RAG ingestion touch untrusted third-party web pages, creating SSRF, prompt injection, rate-limit ban, and shadow-exfiltration risks if any microservice can open arbitrary outbound sockets. Additionally, default `kind`/`k3s` CNI plugins silently ignore Kubernetes `NetworkPolicy` objects unless replaced with a policy-enforcing CNI.

## Options Considered
1. **Per-service HTTP clients + default kind CNI:** Simpler local setup, but any agent or compromised pod can bypass `robots.txt`, SSRF-probe metadata IPs (`169.254.0.0/16`), or ingest unsanitised prompt injections.
2. **Default-Deny Kubernetes `NetworkPolicy` + Calico CNI + M5 Tool Layer Gateway:**
   - `k8s/07-networkpolicy.yaml` denies all ingress and egress by default, permits only CoreDNS (`53/UDP,TCP`) and required intra-namespace service calls, and grants internet egress (`0.0.0.0/0` minus RFC1918 & link-local) **exclusively to pods labeled `app: tools` (M5)**.
   - M5 (`POST /fetch`) enforces `config/allowlist.yaml` domain rules, private-IP SSRF rejection, `robots.txt` cache, sliding-window rate limits, Redis response cache, and prompt-injection sanitisation.

## Decision
Enforce **Option 2** with `scripts/kind-setup.ps1` disabling `kind`'s default CNI (`disableDefaultCNI: true`) and installing Calico (`v3.29.1`) so NetworkPolicy rules actually drop unauthorized packets.

## Consequences
- **Trade-off:** Adds ~60s cluster bootstrap time for Calico pods; outbound calls to hosted fallback LLMs outside the cluster must either route through a local Ollama/M5 proxy or explicit cluster policy if enabled.
- **Verification:** `scripts/test_networkpolicy.ps1` directly captures both the failing external `curl` from `deploy/scouts` and the succeeding `200 OK` from `deploy/tools`.
