from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import httpx

from conftest import Server
from support import (
    KEEPER_A,
    MEMBER_A,
    add_batch,
    add_reagent,
    assert_error,
    create_request,
    day_offset,
    issue,
    seed_people,
    submit,
)


def test_c4_twenty_concurrent_issues_do_not_oversell(
    client: httpx.Client, db, server: Server
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-04", daily_limit=1000)
    batch = add_batch(db, reagent, lot_no="SCARCE", expiry=day_offset(30), quantity=10)
    request_ids = []
    for index in range(20):
        created = create_request(client, MEMBER_A, [(reagent, 1)], note=f"并发申请 {index + 1}")
        assert submit(client, MEMBER_A, created["id"]).status_code == 200
        request_ids.append(created["id"])

    barrier = threading.Barrier(20)

    def fire(index: int) -> tuple[int, str]:
        with httpx.Client(base_url=server.base_url, timeout=40.0) as local:
            barrier.wait(timeout=15)
            response = issue(local, KEEPER_A, request_ids[index])
            code = ""
            if response.status_code != 200:
                detail = response.json().get("detail")
                code = detail.get("code", "") if isinstance(detail, dict) else ""
            return response.status_code, code

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(fire, range(20)))

    assert [status for status, _ in results].count(200) == 10, results
    failures = [code for status, code in results if status == 409]
    assert len(failures) == 10, results
    assert all(code == "insufficient_stock" for code in failures), results
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 10
    assert db.execute("SELECT coalesce(sum(delta), 0) FROM stock_ledger").fetchone()[0] == -10
    statuses = [row[0] for row in db.execute(
        "SELECT status FROM issuance_requests ORDER BY id"
    ).fetchall()]
    assert statuses.count("issued") == 10
    assert statuses.count("approved") == 10
    assert all(item["issued_qty"] <= item["requested_qty"] for item in [
        get_item for request_id in request_ids
        for get_item in client.get(
            f"/api/v1/requests/{request_id}", headers={"X-User-Id": str(MEMBER_A)}
        ).json()["items"]
    ])


def test_c5_explicit_partial_issue_records_remaining_quantity(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-05", daily_limit=100)
    batch = add_batch(db, reagent, lot_no="PART", expiry=day_offset(20), quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 8)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    first = issue(
        client,
        KEEPER_A,
        created["id"],
        {"items": [{"reagent_id": reagent, "quantity": 3}]},
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "partially_issued"
    assert body["items"][0]["requested_qty"] == 8
    assert body["items"][0]["issued_qty"] == 3
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 7
    assert db.execute(
        "SELECT delta, balance_after FROM stock_ledger ORDER BY id"
    ).fetchall() == [(-3, 7)]

    second = issue(client, KEEPER_A, created["id"])
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["status"] == "issued"
    assert body["items"][0]["issued_qty"] == 8
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 2
    assert db.execute(
        "SELECT delta, balance_after FROM stock_ledger ORDER BY id"
    ).fetchall() == [(-3, 7), (-5, 2)]


def test_c6_ledger_replay_reconciles_every_batch(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-06", daily_limit=100)
    first = add_batch(db, reagent, lot_no="B1", expiry=day_offset(5), quantity=10)
    second = add_batch(db, reagent, lot_no="B2", expiry=day_offset(10), quantity=10)
    third = add_batch(db, reagent, lot_no="B3", expiry=day_offset(20), quantity=10)
    for quantity in (5, 8, 9):
        created = create_request(client, MEMBER_A, [(reagent, quantity)])
        assert submit(client, MEMBER_A, created["id"]).status_code == 200
        response = issue(client, KEEPER_A, created["id"])
        assert response.status_code == 200, response.text

    ledger: dict[int, list[tuple[int, int]]] = {}
    for batch_id in (first, second, third):
        initial, current = db.execute(
            "SELECT initial_quantity, quantity FROM batches WHERE id = %s", (batch_id,)
        ).fetchone()
        rows = db.execute(
            "SELECT delta, balance_after FROM stock_ledger "
            "WHERE batch_id = %s ORDER BY created_at, id",
            (batch_id,),
        ).fetchall()
        running = initial
        for delta, balance_after in rows:
            running += delta
            assert running == balance_after
            assert balance_after >= 0
        assert running == current
        ledger[batch_id] = rows

    assert [[delta for delta, _ in ledger[batch_id]] for batch_id in (first, second, third)] == [
        [-5, -5],
        [-3, -7],
        [-2],
    ]
    total_delta = db.execute("SELECT coalesce(sum(delta), 0) FROM stock_ledger").fetchone()[0]
    total_current = db.execute("SELECT sum(quantity) FROM batches").fetchone()[0]
    assert 30 + total_delta == total_current
