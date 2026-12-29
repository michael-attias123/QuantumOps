-- migrate:up
SET LOCAL ROLE qops_owner;

GRANT USAGE ON SCHEMA qops TO qops_worker, qops_tracker, qops_readonly;

GRANT SELECT ON qops.runs, qops.iterations, qops.remote_jobs, qops.outbox, qops.qpu_usage, qops.gpu_usage, qops.backend_cache
  TO qops_worker, qops_tracker, qops_readonly;
GRANT INSERT, UPDATE ON qops.runs, qops.iterations, qops.remote_jobs, qops.qpu_usage, qops.gpu_usage, qops.backend_cache
  TO qops_worker;
GRANT INSERT ON qops.outbox TO qops_worker;
GRANT UPDATE ON qops.iterations, qops.remote_jobs TO qops_tracker;
GRANT INSERT, UPDATE ON qops.outbox, qops.qpu_usage, qops.gpu_usage TO qops_tracker;

-- Row-level security denies every role without a policy, such as Supabase's `anon` and `authenticated`. Our own roles
-- get one here: the alternative, BYPASSRLS on each login, would also open Supabase's own tables. What each role may
-- do with the rows is decided by the grants above.
DO $$
DECLARE
  name text;
BEGIN
  FOREACH name IN ARRAY ARRAY['runs', 'iterations', 'remote_jobs', 'outbox', 'qpu_usage', 'gpu_usage', 'backend_cache'] LOOP
    EXECUTE format('ALTER TABLE qops.%I ENABLE ROW LEVEL SECURITY', name);
    EXECUTE format('CREATE POLICY platform ON qops.%I TO qops_worker, qops_tracker USING (true) WITH CHECK (true)', name);
    EXECUTE format('CREATE POLICY readonly ON qops.%I FOR SELECT TO qops_readonly USING (true)', name);
  END LOOP;
END
$$;

-- migrate:down
SET LOCAL ROLE qops_owner;
DO $$
DECLARE
  name text;
BEGIN
  FOREACH name IN ARRAY ARRAY['runs', 'iterations', 'remote_jobs', 'outbox', 'qpu_usage', 'gpu_usage', 'backend_cache'] LOOP
    EXECUTE format('DROP POLICY platform ON qops.%I', name);
    EXECUTE format('DROP POLICY readonly ON qops.%I', name);
    EXECUTE format('ALTER TABLE qops.%I DISABLE ROW LEVEL SECURITY', name);
  END LOOP;
END
$$;
REVOKE ALL ON ALL TABLES IN SCHEMA qops FROM qops_worker, qops_tracker, qops_readonly;
REVOKE USAGE ON SCHEMA qops FROM qops_worker, qops_tracker, qops_readonly;
