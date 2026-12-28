from __future__ import annotations

import httpx

from support import (
    APPROVER_A,
    APPROVER_B,
    KEEPER_A,
    MEMBER_A,
    MEMBER_B,
    UNQUALIFIED_APPROVER,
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


def test_d3_override_roles_scope_quantity_and_uniqueness(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-03A", daily_limit=5)
    other = add_reagent(db, code="D-N-03B", daily_limit=5)
    add_batch(db, reagent, lot_no="OV-A", quantity=20)
    add_batch(db, other, lot_no="OV-B", quantity=20)
    created = create_request(client, APPROVER_A, [(reagent, 4)])
    assert submit(client, APPROVER_A, created["id"]).status_code == 200

    assert_error(
        override(client, APPROVER_A, created["id"], reagent, 3),
        403,
        "self_review_forbidden",
    )
    for actor in (UNQUALIFIED_APPROVER, KEEPER_A, MEMBER_B):
        assert_error(
            override(client, actor, created["id"], reagent, 3),
            403,
            "reviewer_not_qualified",
        )
    assert_error(
        override(client, APPROVER_B, created["id"], reagent, 5),
        422,
        "override_quantity_too_large",
    )
    assert_error(
        override(client, APPROVER_B, created["id"], other, 3),
        422,
        "override_reagent_not_in_request",
    )
    granted = override(client, APPROVER_B, created["id"], reagent, 3)
    assert granted.status_code == 201, granted.text
    duplicate = override(client, APPROVER_B, created["id"], reagent, 3)
    assert_error(duplicate, 409, "override_already_exists")
    rows = db.execute(
        "SELECT approver_id, approved_quantity FROM limit_overrides WHERE request_id = %s",
        (created["id"],),
    ).fetchall()
    assert rows == [(APPROVER_B, 3)]

    draft = create_request(client, MEMBER_A, [(reagent, 1)])
    assert_error(
        override(client, APPROVER_A, draft["id"], reagent, 1),
        409,
        "invalid_transition",
    )


def test_d4_override_quantity_caps_cumulative_partial_issuance(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-04", daily_limit=5)
    batch = add_batch(db, reagent, lot_no="CAP", quantity=20)
    created = create_request(client, MEMBER_A, [(reagent, 8)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200
    assert override(client, APPROVER_A, created["id"], reagent, 6).status_code == 201

    first = issue(
        client,
        KEEPER_A,
        created["id"],
        {"items": [{"reagent_id": reagent, "quantity": 6}]},
    )
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "partially_issued"
    assert first.json()["items"][0]["issued_qty"] == 6

    second = issue(
        client,
        KEEPER_A,
        created["id"],
        {"items": [{"reagent_id": reagent, "quantity": 2}]},
    )
    assert_error(second, 409, "daily_limit_exceeded")
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 14
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 1
    still = client.get(
        f"/api/v1/requests/{created['id']}", headers={"X-User-Id": str(MEMBER_A)}
    ).json()
    assert still["status"] == "partially_issued"
    assert still["items"][0]["issued_qty"] == 6


def test_d5_daily_limit_is_isolated_by_requester_and_reagent(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent_a = add_reagent(db, code="D-N-05A", daily_limit=5)
    reagent_b = add_reagent(db, code="D-N-05B", daily_limit=5)
    add_batch(db, reagent_a, lot_no="ISO-A", quantity=50)
    add_batch(db, reagent_b, lot_no="ISO-B", quantity=50)

    first = create_request(client, MEMBER_A, [(reagent_a, 5)])
    assert submit(client, MEMBER_A, first["id"]).status_code == 200
    issued = issue(client, KEEPER_A, first["id"])
    assert issued.status_code == 200, issued.text

    second = create_request(client, MEMBER_A, [(reagent_a, 1)])
    assert submit(client, MEMBER_A, second["id"]).status_code == 200
    assert_error(issue(client, KEEPER_A, second["id"]), 409, "daily_limit_exceeded")

    other_user = create_request(client, MEMBER_B, [(reagent_a, 5)])
    assert submit(client, MEMBER_B, other_user["id"]).status_code == 200
    assert issue(client, KEEPER_A, other_user["id"]).status_code == 200

    other_reagent = create_request(client, MEMBER_A, [(reagent_b, 5)])
    assert submit(client, MEMBER_A, other_reagent["id"]).status_code == 200
    assert issue(client, KEEPER_A, other_reagent["id"]).status_code == 200


def test_d6_daily_limit_resets_when_ledger_moves_to_previous_utc_day(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="D-N-06", daily_limit=5)
    add_batch(db, reagent, lot_no="DAY", quantity=20)
    first = create_request(client, MEMBER_A, [(reagent, 4)])
    assert submit(client, MEMBER_A, first["id"]).status_code == 200
    assert issue(client, KEEPER_A, first["id"]).status_code == 200

    # Move the completed deduction to the previous UTC day. It still belongs to
    # the same request and stock balance, but must no longer count against today.
    db.execute("UPDATE stock_ledger SET created_at = created_at - interval '1 day'")
    second = create_request(client, MEMBER_A, [(reagent, 4)])
    assert submit(client, MEMBER_A, second["id"]).status_code == 200
    issued = issue(client, KEEPER_A, second["id"])
    assert issued.status_code == 200, issued.text
    assert issued.json()["status"] == "issued"
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 2
