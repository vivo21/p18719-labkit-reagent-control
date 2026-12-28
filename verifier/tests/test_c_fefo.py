from __future__ import annotations

import httpx

from support import (
    KEEPER_A,
    MEMBER_A,
    add_batch,
    add_reagent,
    assert_error,
    create_request,
    day_offset,
    get_request,
    issue,
    seed_people,
    submit,
)


def test_c1_issue_uses_earliest_expiry_not_lowest_batch_id(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-01", daily_limit=100)
    late = add_batch(db, reagent, lot_no="LATE", expiry=day_offset(40), quantity=10)
    early = add_batch(db, reagent, lot_no="EARLY", expiry=day_offset(5), quantity=4)
    created = create_request(client, MEMBER_A, [(reagent, 2)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    response = issue(client, KEEPER_A, created["id"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "issued"
    rows = db.execute(
        "SELECT batch_id, delta, balance_after FROM stock_ledger "
        "WHERE request_id = %s ORDER BY id",
        (created["id"],),
    ).fetchall()
    assert rows == [(early, -2, 2)]
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (early,)).fetchone()[0] == 2
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (late,)).fetchone()[0] == 10


def test_c2_cross_batch_deduction_skips_expired_batches(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-02", daily_limit=100)
    late = add_batch(db, reagent, lot_no="LATE", expiry=day_offset(30), quantity=10)
    expired = add_batch(db, reagent, lot_no="EXPIRED", expiry=day_offset(-2), quantity=50)
    second = add_batch(db, reagent, lot_no="SECOND", expiry=day_offset(8), quantity=4)
    early = add_batch(db, reagent, lot_no="EARLY", expiry=day_offset(3), quantity=3)
    created = create_request(client, MEMBER_A, [(reagent, 6)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    response = issue(client, KEEPER_A, created["id"])
    assert response.status_code == 200, response.text
    rows = db.execute(
        "SELECT batch_id, delta, balance_after FROM stock_ledger "
        "WHERE request_id = %s ORDER BY id",
        (created["id"],),
    ).fetchall()
    assert rows == [(early, -3, 0), (second, -3, 1)]
    quantities = {
        batch_id: db.execute(
            "SELECT quantity FROM batches WHERE id = %s", (batch_id,)
        ).fetchone()[0]
        for batch_id in (late, expired, second, early)
    }
    assert quantities == {late: 10, expired: 50, second: 1, early: 0}


def test_c3_insufficient_eligible_stock_rolls_back_the_whole_request(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    first = add_reagent(db, code="C-N-03A", name="试剂甲", daily_limit=100)
    second = add_reagent(db, code="C-N-03B", name="试剂乙", daily_limit=100)
    first_batch = add_batch(db, first, lot_no="OK", expiry=day_offset(20), quantity=5)
    second_batch = add_batch(db, second, lot_no="LOW", expiry=day_offset(10), quantity=1)
    expired_batch = add_batch(
        db, second, lot_no="EXPIRED", expiry=day_offset(-1), quantity=100
    )
    created = create_request(client, MEMBER_A, [(first, 3), (second, 2)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    response = issue(client, KEEPER_A, created["id"])
    detail = assert_error(response, 409, "insufficient_stock")
    assert detail["reagent_id"] == second
    assert db.execute(
        "SELECT quantity FROM batches WHERE id = %s", (first_batch,)
    ).fetchone()[0] == 5
    assert db.execute(
        "SELECT quantity FROM batches WHERE id = %s", (second_batch,)
    ).fetchone()[0] == 1
    assert db.execute(
        "SELECT quantity FROM batches WHERE id = %s", (expired_batch,)
    ).fetchone()[0] == 100
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 0
    still = get_request(client, MEMBER_A, created["id"])
    assert still["status"] == "approved"
    assert all(item["issued_qty"] == 0 for item in still["items"])


def test_c4_equal_expiry_dates_use_lowest_batch_id(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="C-N-04", daily_limit=100)
    first = add_batch(db, reagent, lot_no="S1", expiry=day_offset(7), quantity=2)
    second = add_batch(db, reagent, lot_no="S2", expiry=day_offset(7), quantity=5)
    add_batch(db, reagent, lot_no="S3", expiry=day_offset(8), quantity=5)
    created = create_request(client, MEMBER_A, [(reagent, 3)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    issued = issue(client, KEEPER_A, created["id"])
    assert issued.status_code == 200, issued.text
    rows = db.execute(
        "SELECT batch_id, delta, balance_after FROM stock_ledger ORDER BY id"
    ).fetchall()
    assert rows == [(first, -2, 0), (second, -1, 4)]
