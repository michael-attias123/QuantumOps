-- Run once per database by its admin (`postgres` on Supabase), before the first migration. Safe to rerun.
-- Migrations run with a short-lived login that can't create roles, so roles and the schema are made here.
--
--   qops_owner     owns every object; migrator logins are members and switch to it
--   qops_worker    L1/L3 pods          qops_tracker   job-tracker
--   qops_readonly  Grafana
--
-- None of them can log in. Vault creates logins as members of one of them.

DO $$
DECLARE
  name text;
BEGIN
  FOREACH name IN ARRAY ARRAY['qops_owner', 'qops_worker', 'qops_tracker', 'qops_readonly'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN', name);
    END IF;
  END LOOP;
END
$$;

-- Lets the admin hand the schema to qops_owner. From Postgres 16, creating a role doesn't make you a full member.
GRANT qops_owner TO CURRENT_USER;

-- Its own schema, not `public`: Supabase's Data API serves only the schemas it is told to.
CREATE SCHEMA IF NOT EXISTS qops AUTHORIZATION qops_owner;
REVOKE ALL ON SCHEMA qops FROM PUBLIC;

-- dbmate would create this table as whichever login runs first, and that login expires.
SET ROLE qops_owner;
CREATE TABLE IF NOT EXISTS qops.schema_migrations (version varchar(128) PRIMARY KEY);
ALTER TABLE qops.schema_migrations ENABLE ROW LEVEL SECURITY;
RESET ROLE;
