from __future__ import annotations

import os
import subprocess
import sys

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

from conftest import Server


def _plain_dsn(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def test_f1_seed_history_replays_and_preserves_quantities(server: Server) -> None:
    admin_dsn = os.environ.get(
        "LABKIT_ADMIN_DSN",
        "postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres",
    )
    db_name = f"{os.environ.get('LABKIT_TEST_DB', 'labkit_verify')}_seed"
    seed_url = make_url(admin_dsn).set(
        drivername="postgresql+psycopg", database=db_name
    ).render_as_string(hide_password=False)
    env = os.environ.copy()
    env["LABKIT_DATABASE_URL"] = seed_url

    with psycopg.connect(_plain_dsn(admin_dsn), autocommit=True) as admin:
        admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name))
        )
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
    try:
        migration = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=str(server.api_dir),
            env=env,
            capture_output=True,
            text=True,
        )
        assert migration.returncode == 0, migration.stderr or migration.stdout
        seeded = subprocess.run(
            [sys.executable, "seed.py", "--reset"],
            cwd=str(server.api_dir),
            env=env,
            capture_output=True,
            text=True,
        )
        assert seeded.returncode == 0, seeded.stderr or seeded.stdout

        conn = psycopg.connect(_plain_dsn(seed_url), autocommit=True)
        try:
            counts = {
                "labs": conn.execute("SELECT count(*) FROM labs").fetchone()[0],
                "users": conn.execute("SELECT count(*) FROM users").fetchone()[0],
                "reagents": conn.execute("SELECT count(*) FROM reagents").fetchone()[0],
                "batches": conn.execute("SELECT count(*) FROM batches").fetchone()[0],
                "requests": conn.execute("SELECT count(*) FROM issuance_requests").fetchone()[0],
                "ledger": conn.execute("SELECT count(*) FROM stock_ledger").fetchone()[0],
            }
            assert counts == {
                "labs": 6,
                "users": 20,
                "reagents": 52,
                "batches": 120,
                "requests": 253,
                "ledger": 500,
            }, counts
            roles = dict(
                conn.execute(
                    "SELECT role, count(*) FROM users GROUP BY role ORDER BY role"
                ).fetchall()
            )
            assert roles["member"] == 13
            assert roles["storekeeper"] == 4
            assert roles["approver"] == 3
            assert conn.execute(
                "SELECT count(*) FROM users WHERE role = 'approver' AND qualified_reviewer"
            ).fetchone()[0] == 3
            assert conn.execute(
                "SELECT count(*) FROM reagents WHERE is_hazardous"
            ).fetchone()[0] == 12
            assert conn.execute(
                "SELECT count(*) FROM reagents WHERE NOT is_hazardous"
            ).fetchone()[0] == 40

            mismatch_rows, mismatch_batches = conn.execute(
                "WITH replay AS ("
                " SELECT l.id, l.batch_id, l.delta, l.balance_after, b.initial_quantity,"
                "        sum(l.delta) OVER ("
                "          PARTITION BY l.batch_id ORDER BY l.created_at, l.id"
                "          ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW"
                "        ) AS running"
                " FROM stock_ledger l JOIN batches b ON b.id = l.batch_id"
                ") SELECT count(*), count(DISTINCT batch_id) FROM replay"
                " WHERE initial_quantity + running <> balance_after"
            ).fetchone()
            assert (mismatch_rows, mismatch_batches) == (0, 0)
            final_mismatches = conn.execute(
                "SELECT count(*) FROM batches b WHERE b.quantity <> b.initial_quantity +"
                " COALESCE((SELECT sum(l.delta) FROM stock_ledger l"
                "           WHERE l.batch_id = b.id), 0)"
            ).fetchone()[0]
            assert final_mismatches == 0
        finally:
            conn.close()
    finally:
        with psycopg.connect(_plain_dsn(admin_dsn), autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(db_name)
                )
            )
