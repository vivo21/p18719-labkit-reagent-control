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
    today_utc,
)


def test_d3_expiry_warning_lists_only_positive_stock_within_thirty_days(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-03", name="效期试剂")
    expired = add_batch(db, reagent, lot_no="EXPIRED", expiry=day_offset(-1), quantity=5)
    today = add_batch(db, reagent, lot_no="TODAY", expiry=today_utc(), quantity=2)
    seven = add_batch(db, reagent, lot_no="D7", expiry=day_offset(7), quantity=3)
    eight = add_batch(db, reagent, lot_no="D8", expiry=day_offset(8), quantity=4)
    empty = add_batch(db, reagent, lot_no="EMPTY", expiry=day_offset(10), quantity=0)
    thirty = add_batch(db, reagent, lot_no="D30", expiry=day_offset(30), quantity=5)
    later = add_batch(db, reagent, lot_no="D31", expiry=day_offset(31), quantity=6)

    response = client.get(
        "/api/v1/alerts/expiry?horizon_days=30", headers={"X-User-Id": str(MEMBER_A)}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["today"] == today_utc().isoformat()
    assert body["horizon_days"] == 30
    assert [row["batch_id"] for row in body["items"]] == [today, seven, eight, thirty]
    assert [(row["days_left"], row["severity"]) for row in body["items"]] == [
        (0, "critical"),
        (7, "critical"),
        (8, "warning"),
        (30, "warning"),
    ]
    assert all(row["quantity"] > 0 for row in body["items"])
    assert {row["batch_id"] for row in body["items"]}.isdisjoint({expired, empty, later})


def test_d4_seven_day_boundary_escalates_to_critical(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-04")
    six = add_batch(db, reagent, lot_no="D6", expiry=day_offset(6), quantity=1)
    seven = add_batch(db, reagent, lot_no="D7", expiry=day_offset(7), quantity=1)
    eight = add_batch(db, reagent, lot_no="D8", expiry=day_offset(8), quantity=1)
    response = client.get(
        "/api/v1/alerts/expiry?horizon_days=30", headers={"X-User-Id": str(MEMBER_A)}
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [row["batch_id"] for row in items] == [six, seven, eight]
    assert [row["severity"] for row in items] == ["critical", "critical", "warning"]


def test_d5_expired_batch_is_frozen_and_never_issued(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-05", daily_limit=100)
    expired = add_batch(db, reagent, lot_no="FROZEN", expiry=day_offset(-1), quantity=100)
    created = create_request(client, MEMBER_A, [(reagent, 1)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200
    assert_error(issue(client, KEEPER_A, created["id"]), 409, "insufficient_stock")
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (expired,)).fetchone()[0] == 100
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 0
    still = get_request(client, MEMBER_A, created["id"])
    assert still["status"] == "approved"
    assert still["items"][0]["issued_qty"] == 0


def test_d6_alert_horizon_bounds_and_same_expiry_order(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-06")
    today1 = add_batch(db, reagent, lot_no="T1", expiry=today_utc(), quantity=2)
    today2 = add_batch(db, reagent, lot_no="T2", expiry=today_utc(), quantity=2)
    tomorrow = add_batch(db, reagent, lot_no="T3", expiry=day_offset(1), quantity=2)
    two_days = add_batch(db, reagent, lot_no="T4", expiry=day_offset(2), quantity=2)
    add_batch(db, reagent, lot_no="EXP", expiry=day_offset(-1), quantity=2)

    headers = {"X-User-Id": str(MEMBER_A)}
    one = client.get("/api/v1/alerts/expiry?horizon_days=1", headers=headers)
    assert one.status_code == 200, one.text
    assert [row["batch_id"] for row in one.json()["items"]] == [today1, today2, tomorrow]
    thirty = client.get("/api/v1/alerts/expiry", headers=headers)
    assert thirty.status_code == 200, thirty.text
    assert [row["batch_id"] for row in thirty.json()["items"]] == [
        today1,
        today2,
        tomorrow,
        two_days,
    ]
    for bad_horizon in (0, 91):
        invalid = client.get(
            f"/api/v1/alerts/expiry?horizon_days={bad_horizon}", headers=headers
        )
        assert invalid.status_code == 422, invalid.text
