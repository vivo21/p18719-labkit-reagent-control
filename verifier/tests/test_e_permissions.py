from __future__ import annotations

import httpx

from support import (
    KEEPER_A,
    MEMBER_A,
    MEMBER_B,
    add_batch,
    add_reagent,
    assert_error,
    create_request,
    get_request,
    issue,
    review,
    seed_people,
    submit,
)


def test_e1_ordinary_member_cannot_review(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="E-H-01", hazardous=True)
    add_batch(db, reagent, quantity=5)
    created = create_request(client, MEMBER_A, [(reagent, 1)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200
    assert_error(
        review(client, MEMBER_B, created["id"], "approve"),
        403,
        "reviewer_not_qualified",
    )
    still = get_request(client, MEMBER_A, created["id"])
    assert still["status"] == "pending_review"
    assert still["reviewed_by"] is None


def test_e2_only_storekeeper_can_issue_approved_request(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="E-N-02")
    batch = add_batch(db, reagent, quantity=5)
    created = create_request(client, MEMBER_A, [(reagent, 2)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200
    assert_error(issue(client, MEMBER_A, created["id"]), 403, "storekeeper_required")
    response = issue(client, KEEPER_A, created["id"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "issued"
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 3
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 1
