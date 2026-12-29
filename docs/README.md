# QuantumOps documentation

| Start with | For |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | the whole system design: levels, flows, components, secrets, GitOps, layout (§13) |
| [ROADMAP.md](ROADMAP.md) | phases P0–P12, each with a checklist and a Definition of Done |
| [phases/](phases/) | what each finished phase delivered (`pN-overview.md`) and what to prepare (`pN-prerequisites.md`) |
| [adr/](adr/) | architecture decision records: why things are the way they are |
| [reference/](reference/) | background material: the [original blueprint](reference/original-blueprint.md), [pin matrix](reference/compat-matrix.md), [cloud vendor comparison](reference/cloud-vendors.md) |

Researcher guides live next to the code: [research/algorithms/README.md](../research/algorithms/README.md).
Contributing rules: [.github/CONTRIBUTING.md](../.github/CONTRIBUTING.md). Runbooks: [OCI cluster](runbooks/oci-cluster.md), [GitOps](runbooks/gitops.md), [agent workflow](runbooks/agent-workflow.md).

## Phase status
| Phase | Overview |
|---|---|
| P0 Foundations | [p0-overview.md](phases/p0-overview.md) ✅ |
| P1 L0 contract + local runtime | [p1-overview.md](phases/p1-overview.md) ✅ |
| P2 Cloud cluster | [p2-overview.md](phases/p2-overview.md) ✅ (prerequisites: [p2-prerequisites.md](phases/p2-prerequisites.md)) |
| P3 GitOps bootstrap | [p3-overview.md](phases/p3-overview.md) ✅ |
| P4 Secrets from the shared Vault | [p4-overview.md](phases/p4-overview.md) ✅ |
| P5 State layer | next |
