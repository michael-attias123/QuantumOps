# P4 overview — Secrets from the shared Vault

**Status:** done 2026-12-29 (`make verify-p4` passes).

## Goal
The cluster gets its credentials from the Vault that all projects share, and holds no Vault credential itself.

## What was built
| Piece | Where |
|---|---|
| External Secrets Operator (ESO), chart 2.14.0 | [`deploy/platform/external-secrets/`](../../deploy/platform/external-secrets/) |
| `ClusterSecretStore vault` and the Tailscale `ExternalSecret` | [`deploy/platform/external-secrets-config/`](../../deploy/platform/external-secrets-config/) |
| Copy QuantumOps' values into Vault | [`seed-secrets.sh`](../../deploy/bootstrap/scripts/seed-secrets.sh) |
| Phase checks | [`verify-p4.sh`](../../deploy/bootstrap/scripts/verify-p4.sh), [`tests/test_verify_p4.py`](../../tests/test_verify_p4.py) |
| Make targets | `seed-secrets`, `secrets-status`, `secrets-sync` in [`make/deploy.mk`](../../make/deploy.mk); `verify-p4` |
| Shared security checks in CI | `security.yml@main` from shared-platform, called by [`ci.yml`](../../.github/workflows/ci.yml) |
| Vault login, policies and the cluster's public key | `projects/quantumops.yaml` and `stacks/vault-config/clusters/qops.pub.pem` in [shared-platform](https://github.com/michael-attias123/shared-platform) (its PR #6) |
| Decision, runbook | [ADR 0013](../adr/0013-shared-vault.md), [GitOps runbook](../runbooks/gitops.md) |

New in the cluster:

| Wave | Application | What |
|---|---|---|
| 0 | `external-secrets` | ESO, its webhook and its certificate controller |
| 1 | `external-secrets-config` | the store, and the `ExternalSecret` for `tailscale/operator-oauth` |

ESO's three pods use about 105 MiB. The node uses 2.6 GiB of memory (21%).

**How it works:** ESO asks Kubernetes for a short-lived token of its own service account and logs in to Vault with it. Vault
trusts the cluster's public key. ESO then copies `kv/quantumops/tailscale` into a Kubernetes Secret and refreshes it every hour.

## How to use it
```bash
make secrets-status    # is the store ready, are the secrets synced
make secrets-sync      # read Vault again now
make seed-secrets      # put QuantumOps' values in Vault (after `make vault-login` in shared-platform)
make verify-p4         # phase checks; deletes the Tailscale Secret once to prove it comes back
```
Adding a secret: see the [GitOps runbook](../runbooks/gitops.md).

## Definition of Done — evidence
From the owner's `make verify-p4` run on 2026-12-29, on `main` at `9b56939`
([CI green](https://github.com/michael-attias123/QuantumOps/actions/runs/52539329616)).

| Check | Result |
|---|---|
| The shared Vault answers, initialized and unsealed | ✅ `shared Vault is up` |
| Store Ready, `operator-oauth` shows `SecretSynced` | ✅ `ClusterSecretStore vault is Ready`; `ExternalSecret tailscale/operator-oauth: SecretSynced` |
| A deleted Secret comes back within a minute | ✅ `recreated from Vault after 0s` (already back at the first check) |
| The Tailscale operator keeps working | ✅ its deployment is ready, and the Argo CD UI answered on the tailnet. See the first limitation |
| `make verify-p3` still passes | ✅ `P3 verified`, all 8 Applications Synced and Healthy; `tofu plan` for `infra/oci`: `No changes` |
| gitleaks is clean | ✅ both secret scans pass in the CI run above |

## What went wrong and how it was fixed
- **The delete test could have removed the only copy of the Tailscale Secret.** The first script ran it even when Vault was
  down. It now runs only after the other checks pass, and a test covers that.
- **The rebuild steps were in the wrong order.** A rebuilt cluster has a new key that Vault doesn't know, so `make bootstrap`
  would wait for a Secret that can't arrive. The runbook now registers the key first. This was found by reading, not by a rebuild.

## Decisions
[ADR 0013](../adr/0013-shared-vault.md): one Vault for every project, on its own VM and configured only in shared-platform. There
is no Vault in this cluster.

## Limitations
- The Tailscale operator hasn't restarted since P3, so a fresh login with the credentials from Vault hasn't been seen yet.
- A cluster rebuild with P4 in place hasn't been tested. It needs a shared-platform PR for the new key.
- If Vault is down, existing Secrets stay but aren't refreshed.
- Every Vault login of this project can read all of `kv/quantumops/*`. P5 asks shared-platform for narrower logins.

## Next: P5 — State layer (Supabase)
Durable state in Postgres and S3, with database logins from the shared Vault.
