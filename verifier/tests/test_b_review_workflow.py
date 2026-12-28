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
    get_request,
    issue,
    review,
    seed_people,
    submit,
)


def _pending_hazardous(client: httpx.Client, db, actor: int = MEMBER_A) -> tuple[int, int]:
    reagent = add_reagent(db, code=f"B-H-{actor}", hazardous=True)
    add_batch(db, reagent, quantity=12)
    created = create_request(client, actor, [(reagent, 2)])
    assert submit(client, actor, created["id"]).status_code == 200
    assert get_request(client, actor, created["id"])["status"] == "pending_review"
    return created["id"], reagent


def test_b1_qualified_independent_reviewer_enables_hazardous_issue(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    request_id, _ = _pending_hazardous(client, db)
    response = review(client, APPROVER_A, request_id, "approve")
    assert response.status_code == 200, response.text
    approved = response.json()
    assert approved["status"] == "approved"
    assert approved["reviewed_by"] == APPROVER_A
    assert approved["reviewed_at"] is not None
    issued = issue(client, KEEPER_A, request_id)
    assert issued.status_code == 200, issued.text
    assert issued.json()["status"] == "issued"


def test_b2_reviewer_cannot_review_own_request(client: httpx.Client, db) -> None:
    seed_people(db)
    request_id, _ = _pending_hazardous(client, db, APPROVER_A)
    response = review(client, APPROVER_A, request_id, "approve")
    assert_error(response, 403, "self_review_forbidden")
    still = get_request(client, APPROVER_A, request_id)
    assert still["status"] == "pending_review"
    assert still["reviewed_by"] is None


def test_b3_members_and_unqualified_approvers_cannot_review(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    request_id, _ = _pending_hazardous(client, db)
    assert_error(review(client, MEMBER_B, request_id, "approve"), 403, "reviewer_not_qualified")
    assert_error(
        review(client, UNQUALIFIED_APPROVER, request_id, "approve"),
        403,
        "reviewer_not_qualified",
    )
    still = get_request(client, MEMBER_A, request_id)
    assert still["status"] == "pending_review"
    assert still["reviewed_by"] is None


def test_b4_recorded_review_cannot_be_replaced(client: httpx.Client, db) -> None:
    seed_people(db)
    request_id, _ = _pending_hazardous(client, db)
    assert review(client, APPROVER_A, request_id, "approve").status_code == 200
    assert_error(
        review(client, APPROVER_B, request_id, "approve"), 409, "review_already_recorded"
    )
    assert_error(
        review(client, APPROVER_B, request_id, "reject"), 409, "review_already_recorded"
    )
    still = get_request(client, MEMBER_A, request_id)
    assert still["reviewed_by"] == APPROVER_A
    assert still["status"] == "approved"


def test_b5_pending_review_cannot_be_issued_and_only_approver_reviews(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    request_id, reagent = _pending_hazardous(client, db)
    assert_error(issue(client, KEEPER_A, request_id), 409, "invalid_transition")
    assert_error(review(client, KEEPER_A, request_id, "approve"), 403, "reviewer_not_qualified")
    still = get_request(client, MEMBER_A, request_id)
    assert still["status"] == "pending_review"
    assert still["items"][0]["reagent_id"] == reagent
    assert still["items"][0]["issued_qty"] == 0


def test_b6_partially_issued_request_keeps_recorded_reviewer(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    request_id, reagent = _pending_hazardous(client, db)
    assert review(client, APPROVER_A, request_id, "approve").status_code == 200
    partial = issue(
        client,
        KEEPER_A,
        request_id,
        {"items": [{"reagent_id": reagent, "quantity": 1}]},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["status"] == "partially_issued"

    assert_error(
        review(client, APPROVER_B, request_id, "approve"),
        409,
        "review_already_recorded",
    )
    assert_error(
        review(client, APPROVER_B, request_id, "reject"),
        409,
        "review_already_recorded",
    )
    still = get_request(client, MEMBER_A, request_id)
    assert still["status"] == "partially_issued"
    assert still["reviewed_by"] == APPROVER_A
