from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import make_url


@dataclass
class Server:
    base_url: str
    database_url: str
    root: Path
    api_dir: Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _plain_dsn(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def server() -> Server:
    root = Path(os.environ.get("LABKIT_VERIFIER_REPO") or _repo_root()).resolve()
    api_dir = root / "api"
    admin_dsn = os.environ.get(
        "LABKIT_ADMIN_DSN",
        "postgresql://postgres:clawhunt123@127.0.0.1:5433/postgres",
    )
    db_name = os.environ.get("LABKIT_TEST_DB", "labkit_verify")
    admin = make_url(admin_dsn)
    database_url = (
        admin.set(drivername="postgresql+psycopg", database=db_name).render_as_string(
            hide_password=False
        )
    )

    with psycopg.connect(_plain_dsn(admin_dsn), autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name))
        )
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))

    env = os.environ.copy()
    env["LABKIT_DATABASE_URL"] = database_url
    migration = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=str(api_dir),
        env=env,
        text=True,
        capture_output=True,
    )
    if migration.returncode != 0:
        raise RuntimeError(
            "alembic upgrade failed\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (migration.stdout, migration.stderr)
        )

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    log_dir = Path(tempfile.mkdtemp(prefix="labkit-server-"))
    stdout_path = log_dir / "uvicorn.out"
    stderr_path = log_dir / "uvicorn.err"
    stdout_file = stdout_path.open("w", encoding="utf-8")
    stderr_file = stderr_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(api_dir),
        env=env,
        stdout=stdout_file,
        stderr=stderr_file,
    )
    try:
        deadline = time.monotonic() + 30
        last_error = ""
        while time.monotonic() < deadline:
            if process.poll() is not None:
                stdout_file.flush()
                stderr_file.flush()
                raise RuntimeError(
                    "uvicorn exited early with code %s\nSTDOUT:\n%s\nSTDERR:\n%s"
                    % (
                        process.returncode,
                        stdout_path.read_text(encoding="utf-8", errors="replace"),
                        stderr_path.read_text(encoding="utf-8", errors="replace"),
                    )
                )
            try:
                response = httpx.get(f"{base_url}/api/v1/health", timeout=1.0)
                if response.status_code == 200:
                    break
            except Exception as exc:  # startup polling
                last_error = str(exc)
            time.sleep(0.2)
        else:
            raise RuntimeError(f"uvicorn did not become healthy: {last_error}")
        yield Server(base_url=base_url, database_url=database_url, root=root, api_dir=api_dir)
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        stdout_file.close()
        stderr_file.close()


@pytest.fixture()
def db(server: Server):
    dsn = _plain_dsn(server.database_url)
    conn = psycopg.connect(dsn, autocommit=True)
    conn.execute(
        "TRUNCATE TABLE stock_ledger, limit_overrides, request_items, "
        "issuance_requests, batches, reagents, users, labs RESTART IDENTITY CASCADE"
    )
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture()
def client(server: Server):
    with httpx.Client(base_url=server.base_url, timeout=20.0) as http:
        yield http
