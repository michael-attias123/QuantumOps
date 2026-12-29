"""The state schema, applied with dbmate the way the cluster does it: by a login that is not a superuser.

Needs a throwaway Postgres (QOPS_TEST_DATABASE_URL, a superuser) and dbmate. CI has both.
"""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from psycopg import errors, sql

MIGRATIONS = Path(__file__).parents[1] / "migrations"
TABLES = {
    "runs",
    "iterations",
    "remote_jobs",
    "outbox",
    "qpu_usage",
    "gpu_usage",
    "backend_cache",
}
SERVER = os.environ.get("QOPS_TEST_DATABASE_URL", "")
NEW_RUN = (
    "INSERT INTO qops.runs (experiment, generation, kind, spec, git_sha) "
    "VALUES ('vqe-h2', 1, 'variational', '{}', 'abc') RETURNING id"
)

pytestmark = pytest.mark.skipif(
    not SERVER or shutil.which("dbmate") is None,
    reason="needs QOPS_TEST_DATABASE_URL and dbmate",
)


class Database:
    """A fresh database whose admin, like Supabase's `postgres`, can create roles but isn't a superuser."""

    def __init__(self) -> None:
        suffix = secrets.token_hex(4)
        self.name = f"qops_test_{suffix}"
        self.password = secrets.token_hex(12)
        self.admin = f"qops_test_admin_{suffix}"
        self.logins: dict[str, str] = {}
        for group in ("owner", "worker", "tracker", "readonly", "outsider"):
            self.logins[group] = f"qops_test_{group}_{suffix}"

    def url(self, user: str) -> str:
        server = urlsplit(SERVER)
        host = f"{server.hostname}:{server.port or 5432}"
        return f"postgresql://{user}:{self.password}@{host}/{self.name}?sslmode=disable"

    def connect(self, group: str) -> psycopg.Connection:
        return psycopg.connect(self.url(self.logins[group]))

    def bootstrap(self) -> None:
        script = (MIGRATIONS / "bootstrap" / "roles.sql").read_text(encoding="utf-8")
        with psycopg.connect(self.url(self.admin)) as conn:
            conn.execute(script.encode())

    def create(self) -> None:
        with psycopg.connect(SERVER, autocommit=True) as conn:
            existing = conn.execute(
                "SELECT count(*) FROM pg_roles WHERE rolname LIKE 'qops\\_%' AND rolname NOT LIKE 'qops\\_test\\_%'"
            ).fetchone()
            assert existing == (0,), "this server already has qops roles: use a throwaway one"
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN CREATEROLE CREATEDB PASSWORD {}").format(
                    sql.Identifier(self.admin), sql.Literal(self.password)
                )
            )
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(self.name), sql.Identifier(self.admin)
                )
            )
        self.bootstrap()
        # What Vault will do: a login that is a member of one group role.
        with psycopg.connect(self.url(self.admin)) as conn:
            for group, login in self.logins.items():
                conn.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(login), sql.Literal(self.password)
                    )
                )
                if group != "outsider":
                    conn.execute(
                        sql.SQL("GRANT {} TO {}").format(
                            sql.Identifier(f"qops_{group}"), sql.Identifier(login)
                        )
                    )

    def drop(self) -> None:
        with psycopg.connect(SERVER, autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(self.name))
            )
            groups = ["qops_worker", "qops_tracker", "qops_readonly", "qops_owner"]
            for role in [*self.logins.values(), *groups, self.admin]:
                conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))

    def dbmate(self, command: str) -> None:
        subprocess.run(
            [
                "dbmate",
                "--migrations-dir",
                str(MIGRATIONS),
                "--migrations-table",
                "qops.schema_migrations",
                "--no-dump-schema",
                command,
            ],
            env={**os.environ, "DATABASE_URL": self.url(self.logins["owner"])},
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def tables(self) -> dict[str, tuple[str, bool]]:
        """Table -> (owner, row-level security on)."""
        with psycopg.connect(self.url(self.admin)) as conn:
            rows = conn.execute(
                "SELECT c.relname, r.rolname, c.relrowsecurity FROM pg_class c "
                "JOIN pg_roles r ON r.oid = c.relowner "
                "WHERE c.relnamespace = 'qops'::regnamespace AND c.relkind = 'r'"
            ).fetchall()
        return {name: (owner, rls) for name, owner, rls in rows}


@pytest.fixture(scope="module")
def db() -> Iterator[Database]:
    database = Database()
    try:
        database.create()
        database.dbmate("migrate")
        yield database
    finally:
        database.drop()


def test_every_table_belongs_to_the_owner_role_with_rls_on(db: Database) -> None:
    assert db.tables() == {name: ("qops_owner", True) for name in TABLES | {"schema_migrations"}}


def test_bootstrap_and_migrate_can_run_again(db: Database) -> None:
    before = db.tables()
    db.bootstrap()
    db.dbmate("migrate")
    assert db.tables() == before


def test_worker_writes_state_but_deletes_nothing(db: Database) -> None:
    with db.connect("worker") as conn:
        run = conn.execute(NEW_RUN).fetchone()
        assert run is not None
        conn.execute("INSERT INTO qops.iterations (run_id, n) VALUES (%s, 0)", run)
        conn.execute("INSERT INTO qops.outbox (event_type, payload) VALUES ('x', '{}')")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("DELETE FROM qops.runs")
        conn.rollback()


def test_tracker_cannot_create_runs(db: Database) -> None:
    with db.connect("tracker") as conn:
        conn.execute("INSERT INTO qops.outbox (event_type, payload) VALUES ('x', '{}')")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(NEW_RUN)
        conn.rollback()


def test_readonly_sees_rows_and_changes_none(db: Database) -> None:
    with db.connect("worker") as conn:
        conn.execute("INSERT INTO qops.gpu_usage (provider, week) VALUES ('kaggle', '2026-12-28')")
    with db.connect("readonly") as conn:
        assert conn.execute("SELECT provider FROM qops.gpu_usage").fetchall() == [("kaggle",)]
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("UPDATE qops.gpu_usage SET gpu_hours = 1")
        conn.rollback()


def test_other_logins_see_nothing(db: Database) -> None:
    """Supabase's `anon` is such a role. Row-level security holds even if someone grants it the table."""
    with db.connect("outsider") as conn:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("SELECT 1 FROM qops.runs")
        conn.rollback()
    with db.connect("worker") as conn:
        conn.execute(NEW_RUN.replace("vqe-h2", "hidden"))
    outsider = sql.Identifier(db.logins["outsider"])
    with db.connect("owner") as conn:
        conn.execute("SET ROLE qops_owner")
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA qops TO {}").format(outsider))
        conn.execute(sql.SQL("GRANT SELECT ON qops.runs TO {}").format(outsider))
        conn.commit()
        with db.connect("outsider") as other:
            assert other.execute("SELECT count(*) FROM qops.runs").fetchone() == (0,)
        conn.execute(sql.SQL("REVOKE ALL ON qops.runs FROM {}").format(outsider))
        conn.execute(sql.SQL("REVOKE ALL ON SCHEMA qops FROM {}").format(outsider))


def test_a_repeated_start_or_a_made_up_state_is_refused(db: Database) -> None:
    with db.connect("worker") as conn:
        run = conn.execute(NEW_RUN.replace("vqe-h2", "twice")).fetchone()
        conn.commit()
        with pytest.raises(errors.UniqueViolation):
            conn.execute(NEW_RUN.replace("vqe-h2", "twice"))
        conn.rollback()
        with pytest.raises(errors.CheckViolation):
            conn.execute("UPDATE qops.runs SET status = 'MAYBE' WHERE id = %s", run)
        conn.rollback()


def test_down_and_up_again(db: Database) -> None:
    versions = len(list(MIGRATIONS.glob("*.sql")))
    for _ in range(versions):
        db.dbmate("rollback")
    assert set(db.tables()) == {"schema_migrations"}
    db.dbmate("migrate")
    assert set(db.tables()) == TABLES | {"schema_migrations"}
