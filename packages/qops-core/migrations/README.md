# State schema

[dbmate](https://github.com/amacneil/dbmate) migrations for the state layer (ARCHITECTURE §11), in the Postgres schema `qops`.

| File | Run by | When |
|---|---|---|
| `bootstrap/roles.sql` | the database admin | once per database; safe to rerun |
| `<timestamp>_<name>.sql` | a migrator login, a member of `qops_owner` | every deploy |

```bash
dbmate --migrations-dir packages/qops-core/migrations --migrations-table qops.schema_migrations --no-dump-schema migrate
```

**Writing one**
- Start both parts with `SET LOCAL ROLE qops_owner;`. Without it the new table belongs to a login that expires.
- Name the schema: `qops.runs`, not `runs`.
- A new table needs grants, row-level security and policies, like `state_access` does.
- A migration on `main` is never edited. Add a new one. The live database only ever moves forward: `down` is for tests.

**Tests** need a Postgres server where the login is a superuser, and `dbmate` on the PATH. Without them they are skipped; CI runs them.
```bash
QOPS_TEST_DATABASE_URL=postgresql://postgres:test@localhost:5432/postgres uv run pytest packages/qops-core/tests/test_migrations.py
```
