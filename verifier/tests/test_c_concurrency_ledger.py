from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import httpx

from conftest import Server
from support import (
    KEEPER_A,
    MEMBER_A,
    MEMBER_B,
    add_batch,
    add_reagent,
    assert_error,
    assert_ledger_replay,
    create_request,
    day_offset,
    issue,
    receive,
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
    assert assert_ledger_replay(db) == (1, 10)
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
    assert assert_ledger_replay(db) == (3, 5)


def test_c5_issue_body_rejects_overflow_foreign_nonpositive_and_duplicate(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-05V", daily_limit=100)
    other = add_reagent(db, code="C-N-05F", daily_limit=100)
    batch = add_batch(db, reagent, lot_no="BODY", expiry=day_offset(20), quantity=10)
    add_batch(db, other, lot_no="OTHER", expiry=day_offset(20), quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 5)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    over = issue(
        client, KEEPER_A, created["id"], {"items": [{"reagent_id": reagent, "quantity": 6}]}
    )
    assert_error(over, 422, "invalid_issue_quantity")
    foreign = issue(
        client, KEEPER_A, created["id"], {"items": [{"reagent_id": other, "quantity": 1}]}
    )
    assert_error(foreign, 422, "issue_reagent_not_in_request")
    for bad_quantity in (0, -1):
        invalid = issue(
            client,
            KEEPER_A,
            created["id"],
            {"items": [{"reagent_id": reagent, "quantity": bad_quantity}]},
        )
        assert invalid.status_code == 422, invalid.text
    duplicate = issue(
        client,
        KEEPER_A,
        created["id"],
        {
            "items": [
                {"reagent_id": reagent, "quantity": 1},
                {"reagent_id": reagent, "quantity": 1},
            ]
        },
    )
    assert duplicate.status_code == 422, duplicate.text

    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 10
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 0
    still = client.get(
        f"/api/v1/requests/{created['id']}", headers={"X-User-Id": str(MEMBER_A)}
    ).json()
    assert still["status"] == "approved"
    assert still["items"][0]["issued_qty"] == 0


def test_c6_reissue_after_issued_and_receive_requires_the_requester(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-06R", daily_limit=100)
    add_batch(db, reagent, lot_no="RECV", expiry=day_offset(20), quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 3)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200
    assert issue(client, KEEPER_A, created["id"]).status_code == 200

    assert_error(issue(client, KEEPER_A, created["id"]), 409, "invalid_transition")
    assert_error(receive(client, MEMBER_B, created["id"]), 403, "requester_only")
    received = receive(client, MEMBER_A, created["id"])
    assert received.status_code == 200, received.text
    assert received.json()["status"] == "received"
    assert received.json()["signed_by"] == MEMBER_A
    assert_error(receive(client, MEMBER_A, created["id"]), 409, "request_locked")


def test_c7_explicit_multiline_issue_is_atomic_and_duplicate_rejected(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    first = add_reagent(db, code="C-N-07A", daily_limit=100)
    second = add_reagent(db, code="C-N-07B", daily_limit=100)
    first_batch = add_batch(db, first, lot_no="A", expiry=day_offset(10), quantity=5)
    second_batch = add_batch(db, second, lot_no="B", expiry=day_offset(10), quantity=1)
    created = create_request(client, MEMBER_A, [(first, 2), (second, 3)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    duplicate = issue(
        client,
        KEEPER_A,
        created["id"],
        {
            "items": [
                {"reagent_id": first, "quantity": 1},
                {"reagent_id": first, "quantity": 1},
            ]
        },
    )
    assert duplicate.status_code == 422, duplicate.text
    short = issue(
        client,
        KEEPER_A,
        created["id"],
        {
            "items": [
                {"reagent_id": first, "quantity": 2},
                {"reagent_id": second, "quantity": 3},
            ]
        },
    )
    assert_error(short, 409, "insufficient_stock")
    assert db.execute(
        "SELECT quantity FROM batches WHERE id = %s", (first_batch,)
    ).fetchone()[0] == 5
    assert db.execute(
        "SELECT quantity FROM batches WHERE id = %s", (second_batch,)
    ).fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 0
    still = client.get(
        f"/api/v1/requests/{created['id']}", headers={"X-User-Id": str(MEMBER_A)}
    ).json()
    assert still["status"] == "approved"

    valid = issue(
        client,
        KEEPER_A,
        created["id"],
        {
            "items": [
                {"reagent_id": first, "quantity": 2},
                {"reagent_id": second, "quantity": 1},
            ]
        },
    )
    assert valid.status_code == 200, valid.text
    assert valid.json()["status"] == "partially_issued"
    assert [
        (item["reagent_id"], item["issued_qty"]) for item in valid.json()["items"]
    ] == [(first, 2), (second, 1)]


def test_c8_concurrent_issue_of_same_request_happens_once(
    client: httpx.Client, db, server: Server
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-08", daily_limit=100)
    batch = add_batch(db, reagent, lot_no="ONCE", expiry=day_offset(20), quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 1)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    barrier = threading.Barrier(10)

    def fire(_index: int) -> tuple[int, str]:
        with httpx.Client(base_url=server.base_url, timeout=40.0) as local:
            barrier.wait(timeout=15)
            response = issue(local, KEEPER_A, created["id"])
            code = ""
            if response.status_code != 200:
                detail = response.json().get("detail")
                code = detail.get("code", "") if isinstance(detail, dict) else ""
            return response.status_code, code

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(fire, range(10)))
    assert [status for status, _ in results].count(200) == 1, results
    failures = [(status, code) for status, code in results if status != 200]
    assert len(failures) == 9, results
    assert all(status == 409 and code == "invalid_transition" for status, code in failures), results
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 9
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 1
    assert assert_ledger_replay(db) == (1, 1)


def test_c9_concurrent_daily_limit_is_shared_across_requests(
    client: httpx.Client, db, server: Server
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-09", daily_limit=5)
    batch = add_batch(db, reagent, lot_no="LIMIT", expiry=day_offset(20), quantity=20)
    request_ids = []
    for _index in range(2):
        created = create_request(client, MEMBER_A, [(reagent, 4)])
        assert submit(client, MEMBER_A, created["id"]).status_code == 200
        request_ids.append(created["id"])

    barrier = threading.Barrier(2)

    def fire(request_id: int) -> tuple[int, str]:
        with httpx.Client(base_url=server.base_url, timeout=40.0) as local:
            barrier.wait(timeout=15)
            response = issue(local, KEEPER_A, request_id)
            code = ""
            if response.status_code != 200:
                detail = response.json().get("detail")
                code = detail.get("code", "") if isinstance(detail, dict) else ""
            return response.status_code, code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(fire, request_ids))
    assert [status for status, _ in results].count(200) == 1, results
    assert any(status == 409 and code == "daily_limit_exceeded" for status, code in results), results
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 16
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 1
    assert assert_ledger_replay(db) == (1, 1)
    statuses = [
        row[0]
        for row in db.execute(
            "SELECT status FROM issuance_requests ORDER BY id"
        ).fetchall()
    ]
    assert statuses.count("issued") == 1 and statuses.count("approved") == 1, statuses
