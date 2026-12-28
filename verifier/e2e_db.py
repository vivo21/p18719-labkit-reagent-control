"""Create or drop the isolated database used by the E2E harness.

The printed URL is consumed by run-web.sh and never written to the manifest.
"""
from __future__ import annotations

import os
import sys

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url


def main() -> int:
    action = sys.argv[1] if len(sys.argv) > 1 else "create"
    admin_dsn = os.environ.get(
        "LABKIT_ADMIN_DSN",
        "postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres",
    )
    db_name = os.environ.get("LABKIT_E2E_DB", "labkit_e2e")
    plain_admin = make_url(admin_dsn).set(drivername="postgresql").render_as_string(
        hide_password=False
    )
    with psycopg.connect(plain_admin, autocommit=True) as admin:
        admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name))
        )
        if action == "create":
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
    if action == "create":
        print(
            make_url(admin_dsn)
            .set(drivername="postgresql+psycopg", database=db_name)
            .render_as_string(hide_password=False)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
