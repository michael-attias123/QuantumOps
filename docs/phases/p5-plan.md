# P5 plan: state layer (Supabase)

Written 2026-12-29. Replaces the plan of 2026-11-10 (`phase/p5-state`, commit `6d52548`). Merging this file approves it.

## 1. Goal
Runs, iterations and jobs survive between pods, in a free Supabase project. The cluster uses database logins that
expire, and CI runs the same code against local Postgres and S3.

**Before building:** close P4. `make verify-p4` passed on 2026-12-29; its overview, roadmap status and tag are still open.

## 2. The PRs

| # | Slug | Purpose | Lines | Depends on |
|---|---|---|---|---|
| 1 | `supabase-project` | The free Supabase project in OpenTofu | 300 | — |
| 2 | `migrations` | The seven tables, tested on local Postgres | 350 | — |
| 3 | `pooler-spike` | Do short-lived logins work through the pooler? Yes or no | 250 | 1 |
| 4 | `store-postgres` | Read and write state; only one worker wins a claim | 400 | 2 |
| 5 | `store-artifacts` | Files in S3, signed URLs, round trip of a run | 350 | 4 |
| 6 | `ci-state` | Postgres and SeaweedFS for the `ci` environment | 300 | — |
| — | *request to shared-platform* | Database logins in the shared Vault | — | 3 |
| 7 | `db-credentials` | External Secrets delivers the logins to the cluster | 250 | request |
| 8 | `migration-job` | Migrations run before each deploy | 300 | 2, 7 |
| 9 | `retention` | Daily cleanup, which should also keep the project awake | 300 | 5, 8 |
| 10 | `verify-p5` | The Definition of Done as a script | 250 | 9 |

PRs 1 and 2 can be built together, then 3 and 4. At most two at once (ADR 0014).

## 3. Each PR

**1. `supabase-project`** (platform)
- `infra/supabase/`: project `quantumops`, `prevent_destroy`, and encrypted state like the other stacks. `tofu.sh` and `make/infra.mk` learn the stack.
- The Supabase token is read from `kv/shared/supabase` at plan time. The database password is generated.
- Checks: `make infra-check`, with a test that fails on any size but `nano`, the free one.

**2. `migrations`** (app)
- `packages/qops-core/migrations/` (dbmate): `runs`, `iterations`, `remote_jobs`, `outbox`, `qpu_usage`, `gpu_usage`,
  `backend_cache`, in their own schema `qops`. RLS on, with policies only for the platform's own roles: with none at all,
  our logins would be locked out too.
- `qops_owner` (NOLOGIN) owns every object and migrations run as it, so an expired login never owns a table.
  Group roles hold the grants for worker, tracker and read-only use.
- Checks: CI applies up, down and up again on a Postgres service container; a test checks owners, RLS and grants.

**3. `pooler-spike`** (platform)
- A script that starts a dev-mode Vault on localhost and uses the real pooler. It prints yes or no for each question:
  1. Can Vault create a role through the session pooler?
  2. Can `<role>.<project-ref>` log in, and how long after creation?
  3. Is the login refused after its TTL?
  4. Can Vault rotate its own admin password, given that the pooler's username isn't the role's name?
  5. Do 20 short-lived roles stay within the connection limits?
- **Yes to 1–3:** dynamic logins, 1 hour. **No:** static roles whose passwords Vault rotates. If custom roles can't log in
  at all, stop: that goes back to the owner.
- The script removes only the `qops_spike_*` roles it created. The result becomes ADR 0015, which also records SeaweedFS and
  `qops_owner`; ADR 0003 isn't rewritten.

**4. `store-postgres`** (app)
- `qops_core.store`: an interface and a Postgres version. State changes are conditional updates, and an outbox row is
  written in the same transaction. Owns `uv.lock`.
- Checks: N workers claim one transition at the same time and exactly one wins.

**5. `store-artifacts`** (app)
- A script that creates the private bucket `qops-artifacts` (the provider can't), and an S3 client for `runs/{run_id}/it-{n}/`, signed URLs, and hydrate/dehydrate of a run. Owns `uv.lock`.
- Checks: round trip in CI against SeaweedFS in a container. The same test runs against Supabase in `make verify-p5`.

**6. `ci-state`** (platform)
- Postgres and SeaweedFS manifests, enabled only in `deploy/envs/ci`, with pinned images for amd64 and arm64.
- Checks: `make deploy-check`; a test that `deploy/envs/oci` renders neither of them.

**Request to shared-platform** (its own PR there; the owner merges and applies)
- A `database` mount with a connection to our pooler, and roles `qops-worker`, `qops-tracker`, `qops-migrator` and a rotated
  `qops-grafana-ro`, in the form ADR 0015 picks.
- One Vault login per service account in `qops`, each limited to its own database role. Today's project module gives every
  Kubernetes login the same policies, so this is new work there.
- That repo has no database engine today and none is planned. Its draft PR #7 also edits files under `projects/`.

**7. `db-credentials`** (platform)
- `VaultDynamicSecret` generators and `ExternalSecret`s in `qops`, refreshed every 30 minutes for a 1-hour login, plus the
  S3 keys from `kv/quantumops/storage`. If ADR 0015 picks static roles, the same Secrets come from those.
- `make seed-secrets` also writes the S3 keys.

**8. `migration-job`** (platform)
- dbmate and the migrations go into the `qops-runtime` image. An Argo CD PreSync Job runs them as `qops-migrator`.
- The Job has a deadline. If it fails, the `qops` app stops syncing and the version that is running stays up.

**9. `retention`** (app)
- `qops state prune` and a daily CronJob that keeps the database under 500 MB and the files under 1 GB. It starts in
  dry-run mode; the owner turns deletion on after reading one report.

**10. `verify-p5`** (platform)
- `make verify-p5` and the runbook `docs/runbooks/state-layer.md`: paused project, full storage, failed migration.

## 4. How Done is proven

| Definition of Done | Proof in `make verify-p5` |
|---|---|
| A pod gets a 1-hour login, gone after its TTL | A test pod logs in and prints the role's expiry. The script then issues a login with a short TTL and shows it refused afterwards. With static roles: rotate, and show the old password refused |
| Round trip on Supabase and in CI | The same test file, run against both |
| Exactly one of N workers wins | The claim test, 20 workers, against both |
| Nothing destroyed | `tofu plan -detailed-exitcode` shows no changes on every stack |
| *added:* the public API is closed | An anonymous REST request can't read any `qops` table |

## 5. Your steps, in order
1. Close P4: merge its closing PR and tag it.
2. Merge this plan.
3. Check that the Supabase token is in Vault (prints dates, no values):
   `VAULT_ADDR=https://vault.158-178-129-140.sslip.io vault kv metadata get -mount=kv shared/supabase`.
   If it's missing, create a token in the Supabase dashboard and add it with shared-platform's `scripts/seed.sh`.
4. After PR 1: `make supabase-plan`, check that it only adds, then `make supabase-apply`.
5. After PR 3: run the spike with the command in its PR, and send the yes/no lines.
6. Merge the shared-platform request, then in that repo `make plan STACK=vault-config` and `make apply STACK=vault-config`.
7. Create the S3 keys in the Supabase dashboard (Storage settings), then `make seed-secrets`.
8. After PR 9: read one dry-run report and turn deletion on.
9. After PR 10: `make verify-p5`, then `/phase-close p5`.

The `make supabase-*` and `make verify-p5` targets don't exist yet; PRs 1 and 10 add them.

## 6. Facts this relies on

| Fact | Source |
|---|---|
| Free: 2 active projects per person across organizations, 500 MB database, 1 GB files, 5 GB egress | [pricing](https://supabase.com/pricing), [billing](https://supabase.com/docs/guides/platform/billing-on-supabase) |
| Paused after low database activity for 7 days; "a few user requests to the database each day" is typically enough; can be restored for 1 year | [pausing](https://supabase.com/docs/guides/platform/free-project-pausing) |
| No region in Israel. The region can't be changed later | [regions](https://supabase.com/docs/guides/platform/regions) |
| Free has direct connections over IPv6 only. The shared pooler is IPv4, and custom roles log in as `<role>.<project-ref>` | [connecting](https://supabase.com/docs/guides/database/connecting-to-postgres) |
| Free compute: 60 database connections, 200 pooler clients, pool size 15 | [compute](https://supabase.com/docs/guides/platform/compute-and-disk) |
| S3 keys reach every bucket in the project and bypass RLS | [S3 authentication](https://supabase.com/docs/guides/storage/s3/authentication) |
| Changing `region` or `organization_id` deletes and recreates the project | [provider](https://github.com/supabase/terraform-provider-supabase/blob/main/docs/resources/project.md) |
| MinIO's repository is no longer maintained; SeaweedFS released 4.59 on 2026-12-21 | [MinIO](https://github.com/minio/minio), [SeaweedFS](https://github.com/seaweedfs/seaweedfs/releases) |
| The cluster runs in `il-jerusalem-1` | the admin computer's OCI profile |

**Unknown, so treated as risks**
- **New roles may be refused by the pooler.** An [open report](https://github.com/orgs/supabase/discussions/51929) describes
  this on a free project, with no confirmed cause. PR 3 answers it before anything depends on it.
- Whether `kv/shared/supabase` has a value, and whether the account still has a free slot (last counted 2026-11-10).
- The provider can't create buckets or S3 keys, and has no switch for the Data API. That API only serves the schemas it is
  told to, and `qops` isn't one of them; RLS blocks it as well.
- Whether the Vault VM may open connections to the pooler on port 5432.
- Whether one daily cleanup run is enough activity to prevent a pause. PR 9 makes several small queries a day if needed.
- External Secrets asks for a new login on every refresh, and its docs don't say it revokes old ones. They'd expire by TTL.

## 7. Decisions for you

| # | Decision | Recommendation |
|---|---|---|
| 1 | Region, which can't be changed later | `eu-central-1` (Frankfurt). Not measured; PR 1 can time it against the other European regions first |
| 2 | Use the account's last free project slot | Yes, if it's still free |
| 3 | Accept rotated passwords if short-lived logins don't work | Yes. The login is then replaced on a schedule instead of expiring |
| 4 | How pods get logins in P5 | External Secrets, already running. One login per pod waits for P6, when there are workflow pods |
| 5 | Backups: free projects have no downloadable ones | Not in P5; record it as a limitation. Decide before P7, when results cost QPU time |

## 8. Entries for `/phase-build`

```json
[
  {"slug": "supabase-project", "title": "infra/supabase: the free project", "builder": "platform", "goal": "OpenTofu stack for the free Supabase project quantumops with encrypted state and prevent_destroy, refused on any plan but Free; make supabase-plan and supabase-apply", "paths": ["infra/supabase/", "infra/scripts/tofu.sh", "infra/bootstrap/lib.sh", "deploy/bootstrap/scripts/common.sh", "make/infra.mk", "tests/"], "checks": ["make infra-check", "make lint"], "dependsOn": []},
  {"slug": "migrations", "title": "qops-core: database migrations", "builder": "app", "goal": "dbmate migrations for the seven state tables, owned by qops_owner, RLS on with policies only for the platform roles, group roles for grants; tested up, down, up on Postgres in CI", "paths": ["packages/qops-core/migrations/", "packages/qops-core/tests/", "pyproject.toml", "uv.lock", "docs/ARCHITECTURE.md", ".github/workflows/ci.yml"], "checks": ["make lint", "make test"], "dependsOn": []},
  {"slug": "pooler-spike", "title": "Spike: Vault logins through the Supabase pooler", "builder": "platform", "goal": "A script with a localhost dev Vault that answers the five questions of the plan, and a draft of ADR 0015 that the owner's run completes", "paths": ["infra/supabase/spike/", "docs/adr/"], "checks": ["make lint"], "dependsOn": ["supabase-project"]},
  {"slug": "store-postgres", "title": "qops-core: Postgres store", "builder": "app", "goal": "Store interface and Postgres implementation with conditional state transitions and a transactional outbox; concurrent claim test", "paths": ["packages/qops-core/src/", "packages/qops-core/tests/", "packages/qops-core/pyproject.toml", "uv.lock"], "checks": ["make lint", "make test"], "dependsOn": ["migrations"]},
  {"slug": "store-artifacts", "title": "qops-core: S3 artifacts", "builder": "app", "goal": "A script that creates the bucket, an S3 artifact client with signed URLs and hydrate/dehydrate of a run, tested against SeaweedFS in CI", "paths": ["packages/qops-core/src/", "packages/qops-core/tests/", "packages/qops-core/pyproject.toml", "uv.lock", ".github/workflows/ci.yml"], "checks": ["make lint", "make test"], "dependsOn": ["store-postgres"]},
  {"slug": "ci-state", "title": "deploy: Postgres and SeaweedFS for ci", "builder": "platform", "goal": "In-cluster Postgres and SeaweedFS, enabled only in the ci environment", "paths": ["deploy/platform/ci-state/", "deploy/apps/values.yaml", "deploy/envs/ci/values.yaml", "deploy/envs/oci/values.yaml", "tests/"], "checks": ["make deploy-check", "make lint", "make test"], "dependsOn": []},
  {"slug": "db-credentials", "title": "deploy: database logins from Vault", "builder": "platform", "goal": "Service accounts, generators and ExternalSecrets for the database logins and S3 keys, in the form ADR 0015 picks; needs the shared-platform request applied first", "paths": ["deploy/platform/state-config/", "deploy/apps/values.yaml", "deploy/envs/", "deploy/bootstrap/scripts/seed-secrets.sh"], "checks": ["make deploy-check", "make lint"], "dependsOn": ["pooler-spike", "ci-state"]},
  {"slug": "migration-job", "title": "deploy: migrations before each sync", "builder": "platform", "goal": "dbmate and the migrations in the qops-runtime image, run by an Argo CD PreSync Job as qops-migrator with a deadline", "paths": ["packages/qops-runtime/Dockerfile", ".dockerignore", "deploy/charts/qops/", "deploy/envs/"], "checks": ["make deploy-check", "make lint"], "dependsOn": ["migrations", "db-credentials"]},
  {"slug": "retention", "title": "Daily retention for database and artifacts", "builder": "app", "goal": "qops state prune and a daily CronJob, in dry-run mode until the owner enables deletion", "paths": ["packages/qops-cli/", "packages/qops-core/", "deploy/charts/qops/", "deploy/envs/", "uv.lock"], "checks": ["make lint", "make test", "make deploy-check"], "dependsOn": ["store-artifacts", "migration-job"]},
  {"slug": "verify-p5", "title": "make verify-p5 and the state-layer runbook", "builder": "platform", "goal": "Script every Definition of Done item of P5 and write the runbook", "paths": ["deploy/bootstrap/scripts/verify-p5.sh", "make/verify.mk", "docs/runbooks/state-layer.md", "tests/"], "checks": ["make lint", "make test"], "dependsOn": ["retention"]}
]
```

## 9. Check against the hard rules

| Rule | Result |
|---|---|
| $0 | Free plan only, and a test rejects paid sizes. A third project would need a paid plan |
| No secrets in Git, output or PRs | Values stay in Vault and encrypted state. The spike prints yes or no only |
| Nothing destroyed | Every plan is additions only, with `prevent_destroy` on the project. Retention deletes old data only after you enable it |
| GitOps | Everything in the cluster comes from `deploy/` |
| Fails halfway | PRs 1–6 don't touch the live cluster. A failed migration stops the sync and leaves the running version up |
| Done items without a PR | None |
