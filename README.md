# QuantumOps

[![ci](https://github.com/michael-attias123/QuantumOps/actions/workflows/ci.yml/badge.svg)](https://github.com/michael-attias123/QuantumOps/actions/workflows/ci.yml)

A GitOps-driven Kubernetes platform for **hybrid quantum-classical workloads** (VQE, QAOA, quantum error
correction). Researchers write plain Qiskit; the platform runs it across CPU, QPU and GPU without anything sitting
idle while jobs wait in cloud quantum queues.

| Level | Runs on | Does |
|---|---|---|
| **L0 · Code** | this repo (`research/algorithms/`) | pure Qiskit: no decorators, no infrastructure imports |
| **L1 · CPU** | Kubernetes CPU pool | build circuits, prepare mitigation/QEC, transpile, cost-check, submit, exit |
| **L2 · QPU** | quantum cloud API | IBM Quantum, IonQ simulator, Braket local simulator, in-cluster emulator |
| **L3 · GPU/CPU** | Kubernetes CPU pool + free remote GPU via API (Kaggle) | error mitigation (M3, ZNE, CDR), QEC decoding (PyMatching, CUDA-Q QEC), optimizer step |

**Stack:** k3s on Oracle Cloud Always Free (reached over Tailscale) · Kaggle GPU API · Argo CD · Argo Workflows · Argo Events · HashiCorp Vault · External Secrets ·
Supabase (Postgres + Storage) · Qiskit 2.x · Prometheus/Grafana/Loki · Kyverno · OpenTofu · GitHub Actions + GHCR

**Principles:** zero-idle compute · state hydration between ephemeral pods · event-driven and pull-based ·
GitOps for everything (including Vault config, DB schema and experiment runs) · **$0 budget with paid paths blocked by default**

## Repository map
| Folder | What's inside |
|---|---|
| [`research/`](research/) | **Start here as a researcher:** `algorithms/` (pure Qiskit) and `experiments/` (run requests) |
| [`packages/`](packages/) | the Python platform (`qops-*` packages, one uv workspace) |
| [`infra/`](infra/) | OpenTofu: the Oracle cluster + Tailscale (`oci/`), GitHub branch protection (`github/`), the CI kind config |
| [`deploy/`](deploy/) | GitOps manifests Argo CD syncs: `apps/` (app of apps), `platform/`, `charts/qops` (QuantumOps workloads), `envs/` |
| [`tests/`](tests/) | repo-wide guards: architecture rules, algorithm contract, pin matrix |
| [`docs/`](docs/) | [index](docs/README.md): architecture, roadmap, decisions, phase overviews |
| [`make/`](make/) | make targets by area (`make help` lists them all) |

Each phase adds only the folders it fills.

## Documentation
See the **[docs index](docs/README.md)**: [Architecture](docs/ARCHITECTURE.md) · [Roadmap](docs/ROADMAP.md) ·
[Phase overviews](docs/phases/) · [Decisions](docs/adr/)

## Quickstart (any computer)
Requirements: `git` and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/michael-attias123/QuantumOps.git && cd QuantumOps
make verify-p0
```

See [CONTRIBUTING.md](.github/CONTRIBUTING.md) for make targets and rules, and [docs/adr/](docs/adr/) for key decisions.

## Try it (no cluster needed)
```bash
uv run qops run --local research/algorithms/ghz_benchmark       # GHZ fidelity
uv run qops run --local research/algorithms/vqe_h2              # VQE for H2, converges to the exact energy
uv run qops run --local research/algorithms/vqe_h2 --max-steps 20   # stop early (writes state.json) ...
uv run qops run --resume .qops/runs/vqe_h2/state.json      # ... and resume with an identical trajectory
uv run qops new algorithm my_algo --kind variational        # scaffold a pure-Qiskit algorithm
```

## The cluster
A single-node k3s cluster on OCI Always Free, reached only over Tailscale; Argo CD keeps it in sync with `main`.
```bash
make kubeconfig        # fetch kubeconfig over Tailscale
make argocd-status     # sync/health of every app
make bootstrap         # install the whole platform from Git on a fresh cluster
```
Details: [OCI cluster runbook](docs/runbooks/oci-cluster.md) · [GitOps runbook](docs/runbooks/gitops.md).

## Status
**P0 — Foundations**, **P1 — L0 contract + local runtime**, **P2 — Cloud cluster** and **P3 — GitOps bootstrap**
done. Next: **P4 — Vault + External Secrets**. Full plan: [ROADMAP](docs/ROADMAP.md).
