# QuantumOps

A Kubernetes platform for hybrid quantum-classical workloads, delivered phase by phase. Design:
`docs/ARCHITECTURE.md`. Phases and their Definition of Done: `docs/ROADMAP.md`. Decisions: `docs/adr/`.

## Hard rules
- **$0.** If a step could cost money, stop and ask. Paid paths stay off by default (ADR 0007).
- **No secrets** in Git, in output or in a PR. They go to Vault, or are sensitive OpenTofu variables.
- **Nothing is destroyed.** A plan that deletes or replaces a resource stops the work and goes to the owner.
- **GitOps.** What runs in the cluster is declared in `deploy/`. No manual `kubectl` changes.
- **The owner merges, applies and logs in.** Agents prepare those steps and write them down.
- **Done means proven.** CI is green, `make verify-pN` passes, and each Definition of Done item has evidence.

## Commands
```bash
make sync | lint | fmt | test     # Python workspace, linters, tests
make infra-check                  # OpenTofu: fmt, validate, mocked tests (no credentials)
make deploy-check                 # helm lint, render each env, kubeconform
make verify-pN                    # Definition of Done of phase N; from P2 it needs the live cluster (owner only)
```

## Code rules
- `research/algorithms/` is pure Qiskit: no `qops_*` imports. `qops_core` imports no other `qops_*` package.
- Dependencies: `uv add --package <pkg> <dep>`, and commit `uv.lock`.
- Make targets go in `make/<area>.mk`, never the root `Makefile`.
- A folder appears only when it gets real files. Planned paths: ARCHITECTURE §13.
- Shell scripts: bash, idempotent, shellcheck-clean.
- Provider limits (OCI, Supabase, GitHub, Tailscale, IBM, Kaggle) are checked in the official docs before they are
  designed around, not found at apply time.

## Branches and PRs (ADR 0014)
- One purpose per PR, about 400 changed lines without lock files. A bigger one says why in its description.
- Branch `phase/pN/<slug>` from the latest `main`, in its own worktree under `.claude/worktrees/`.
  Work outside a phase: `chore/<slug>`.
- A PR that needs another PR waits until that one is merged. At most two PRs are built at once, with no shared files.
- `main` is live: Argo CD deploys it. Unfinished parts stay disabled in `deploy/envs/oci` until the PR that enables them.
- Commit messages: `<area>: <imperative summary>`.
- A PR description says what changed, what was checked, what was **not** checked, and what the owner still has to do.

## Writing
Plain, short sentences. State what was tested and what wasn't. Numbers and dates over adjectives. An accepted ADR is
not rewritten; a new one supersedes it.

## Agent workflow
Three saved workflows in `.claude/workflows/`. Each ends in draft PRs, and merging them is the owner's approval.
How to run them: `docs/runbooks/agent-workflow.md`.

| Run | Agents | Ends with |
|---|---|---|
| `/phase-plan` | researcher → planner | draft PR with `docs/phases/pN-plan.md` |
| `/phase-build` | app-builder or platform-builder → reviewer → docs | one draft PR per planned PR |
| `/phase-close` | closer → docs | draft PR with the overview and the roadmap status |

When the owner asks to build planned PRs, read the `json` block in `docs/phases/pN-plan.md` on `main` and pass those
entries unchanged as `args.prs`. Never merge, apply or tag unless the owner asks for it in this conversation.
