from __future__ import annotations

import httpx

from support import (
    APPROVER_A,
    KEEPER_A,
    MEMBER_A,
    add_batch,
    add_reagent,
    assert_error,
    create_request,
    issue,
    override,
    seed_people,
    submit,
)


def test_d1_daily_limit_excess_is_rejected_without_deduction(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-01", daily_limit=5)
    batch = add_batch(db, reagent, lot_no="LIMIT", quantity=10)
    first = create_request(client, MEMBER_A, [(reagent, 4)])
    assert submit(client, MEMBER_A, first["id"]).status_code == 200
    assert issue(client, KEEPER_A, first["id"]).status_code == 200

    second = create_request(client, MEMBER_A, [(reagent, 2)])
    assert submit(client, MEMBER_A, second["id"]).status_code == 200
    response = issue(client, KEEPER_A, second["id"])
    assert_error(response, 409, "daily_limit_exceeded")
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 6
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 1
    still = client.get(
        f"/api/v1/requests/{second['id']}", headers={"X-User-Id": str(MEMBER_A)}
    ).json()
    assert still["status"] == "approved"
    assert still["items"][0]["issued_qty"] == 0


def test_d2_limit_override_allows_excess_and_records_approver(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-02", daily_limit=5)
    batch = add_batch(db, reagent, lot_no="OVERRIDE", quantity=20)
    first = create_request(client, MEMBER_A, [(reagent, 4)])
    assert submit(client, MEMBER_A, first["id"]).status_code == 200
    assert issue(client, KEEPER_A, first["id"]).status_code == 200

    second = create_request(client, MEMBER_A, [(reagent, 4)])
    assert submit(client, MEMBER_A, second["id"]).status_code == 200
    assert_error(
        override(client, MEMBER_A, second["id"], reagent, 4),
        403,
        "reviewer_not_qualified",
    )
    granted = override(client, APPROVER_A, second["id"], reagent, 4)
    assert granted.status_code == 201, granted.text
    overrides = granted.json()["limit_overrides"]
    assert any(
        row["reagent_id"] == reagent
        and row["approved_quantity"] == 4
        and row["approver_id"] == APPROVER_A
        for row in overrides
    )

    issued = issue(client, KEEPER_A, second["id"])
    assert issued.status_code == 200, issued.text
    assert issued.json()["status"] == "issued"
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 12
    assert db.execute(
        "SELECT approver_id, approved_quantity FROM limit_overrides WHERE request_id = %s",
        (second["id"],),
    ).fetchone() == (APPROVER_A, 4)
    assert db.execute(
        "SELECT sum(-delta) FROM stock_ledger"
    ).fetchone()[0] == 8
