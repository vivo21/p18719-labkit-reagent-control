from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import httpx

APPROVER_A = 18
APPROVER_B = 19
UNQUALIFIED_APPROVER = 21
KEEPER_A = 14
KEEPER_B = 15
MEMBER_A = 1
MEMBER_B = 2
MEMBER_C = 3


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def day_offset(days: int) -> date:
    return today_utc() + timedelta(days=days)


def seed_people(conn) -> None:
    conn.execute(
        "INSERT INTO labs (id, name) VALUES (1, '合成实验室1'), (2, '分析实验室2')"
    )
    people = [
        (1, "member01", "成员 01", "member", False, 1),
        (2, "member02", "成员 02", "member", False, 1),
        (3, "member03", "成员 03", "member", False, 2),
        (4, "member04", "成员 04", "member", False, 1),
        (14, "keeper01", "库管 01", "storekeeper", False, 1),
        (15, "keeper02", "库管 02", "storekeeper", False, 2),
        (18, "reviewer01", "审批人 01", "approver", True, 1),
        (19, "reviewer02", "审批人 02", "approver", True, 2),
        (20, "reviewer03", "审批人 03", "approver", True, 2),
        (21, "reviewer04", "审批人 04", "approver", False, 1),
    ]
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO users (id, username, full_name, role, qualified_reviewer, lab_id) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            people,
        )


def add_reagent(
    conn,
    *,
    code: str = "T-001",
    name: str = "测试试剂",
    category: str = "测试类别",
    hazardous: bool = False,
    daily_limit: int = 100,
) -> int:
    row = conn.execute(
        "INSERT INTO reagents (code, name, category, is_hazardous, daily_limit, unit) "
        "VALUES (%s, %s, %s, %s, %s, '瓶') RETURNING id",
        (code, name, category, hazardous, daily_limit),
    ).fetchone()
    return int(row[0])


def add_batch(
    conn,
    reagent_id: int,
    *,
    lot_no: str = "LOT-001",
    expiry: date | None = None,
    quantity: int = 10,
) -> int:
    expiry_date = expiry or day_offset(60)
    row = conn.execute(
        "INSERT INTO batches (reagent_id, lot_no, expiry_date, initial_quantity, quantity) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (reagent_id, lot_no, expiry_date, quantity, quantity),
    ).fetchone()
    return int(row[0])


def create_request(
    client: httpx.Client,
    actor: int,
    items: list[tuple[int, int]],
    *,
    lab_id: int = 1,
    note: str = "验证用合成申请",
) -> dict:
    response = client.post(
        "/api/v1/requests",
        headers={"X-User-Id": str(actor)},
        json={
            "lab_id": lab_id,
            "items": [{"reagent_id": rid, "quantity": qty} for rid, qty in items],
            "note": note,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def submit(client: httpx.Client, actor: int, request_id: int) -> httpx.Response:
    return client.post(
        f"/api/v1/requests/{request_id}/submit", headers={"X-User-Id": str(actor)}
    )


def review(
    client: httpx.Client, actor: int, request_id: int, decision: str = "approve"
) -> httpx.Response:
    return client.post(
        f"/api/v1/requests/{request_id}/review",
        headers={"X-User-Id": str(actor)},
        json={"decision": decision, "comment": "验证复核"},
    )


def override(
    client: httpx.Client,
    actor: int,
    request_id: int,
    reagent_id: int,
    approved_quantity: int,
) -> httpx.Response:
    return client.post(
        f"/api/v1/requests/{request_id}/limit-overrides",
        headers={"X-User-Id": str(actor)},
        json={
            "reagent_id": reagent_id,
            "approved_quantity": approved_quantity,
            "comment": "验证限量特批",
        },
    )


def issue(
    client: httpx.Client,
    actor: int,
    request_id: int,
    body: dict | None = None,
) -> httpx.Response:
    kwargs = {"headers": {"X-User-Id": str(actor)}}
    if body is not None:
        kwargs["json"] = body
    return client.post(f"/api/v1/requests/{request_id}/issue", **kwargs)


def receive(client: httpx.Client, actor: int, request_id: int) -> httpx.Response:
    return client.post(
        f"/api/v1/requests/{request_id}/receive", headers={"X-User-Id": str(actor)}
    )


def get_request(client: httpx.Client, actor: int, request_id: int) -> dict:
    response = client.get(
        f"/api/v1/requests/{request_id}", headers={"X-User-Id": str(actor)}
    )
    assert response.status_code == 200, response.text
    return response.json()


def assert_ledger_replay(conn) -> tuple[int, int]:
    """Replay every batch in the exact order required by TASK C3.

    Returns (batch_count, ledger_row_count) so callers can also prove that the
    check was not vacuous. The expected running balance is computed here from
    initial_quantity and delta; it never asks the application for a replay.
    """
    batches = conn.execute(
        "SELECT id, initial_quantity, quantity FROM batches ORDER BY id"
    ).fetchall()
    ledger_count = 0
    for batch_id, initial_quantity, current_quantity in batches:
        rows = conn.execute(
            "SELECT id, created_at, delta, balance_after FROM stock_ledger "
            "WHERE batch_id = %s ORDER BY created_at, id",
            (batch_id,),
        ).fetchall()
        running = int(initial_quantity)
        for ledger_id, created_at, delta, balance_after in rows:
            running += int(delta)
            assert running == int(balance_after), (
                batch_id,
                ledger_id,
                str(created_at),
                int(delta),
                int(balance_after),
                running,
            )
            ledger_count += 1
        assert running == int(current_quantity), (
            batch_id,
            running,
            int(current_quantity),
        )
    return len(batches), ledger_count


def assert_error(response: httpx.Response, status_code: int, code: str) -> dict:
    assert response.status_code == status_code, response.text
    body = response.json()
    detail = body.get("detail")
    assert isinstance(detail, dict), body
    assert detail.get("code") == code, body
    return detail
