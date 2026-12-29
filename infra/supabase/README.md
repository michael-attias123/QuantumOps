# infra/supabase — the state database (P5)

One Supabase project, `quantumops`, on the free plan in Frankfurt (`eu-central-1`). It holds runs, iterations, jobs and
result files (ARCHITECTURE §11).

Run it from the admin computer:
```bash
cd ~/shared-platform && make vault-login     # the Supabase token is read from kv/shared/supabase
cd ~/QuantumOps && make supabase-plan        # must show only additions
make supabase-apply
```
With more than one Supabase organization, set `QOPS_SUPABASE_ORG=<slug>` for both commands.

**Before the first apply**
- The region can't be changed later: another region means a new, empty project.
- It takes one of the two active free projects your account may have, across all organizations.

**Safety**
- The script stops unless the organization is on the Free plan, and the size is fixed to `nano`, which only that plan has.
- `prevent_destroy` is set, and `tofu.sh destroy` refuses this stack.
- The database password is generated and lives only in the encrypted state, next to the other stacks' state.
- The Data API serves only the empty `public` schema. The state tables are in `qops`.

**Not managed here:** the provider can't create storage buckets or S3 keys. A later P5 PR adds the bucket with a script; you
create the keys in the dashboard.
