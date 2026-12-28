from __future__ import annotations

import httpx

from support import (
    APPROVER_A,
    APPROVER_B,
    KEEPER_A,
    MEMBER_A,
    MEMBER_B,
    add_batch,
    add_reagent,
    assert_error,
    create_request,
    get_request,
    issue,
    receive,
    review,
    seed_people,
    submit,
)


def test_a1_draft_save_and_roundtrip(client: httpx.Client, db) -> None:
    seed_people(db)
    normal = add_reagent(db, code="A-N-01", name="普通试剂甲")
    hazardous = add_reagent(db, code="A-H-01", name="危化品甲", hazardous=True)
    add_batch(db, normal, lot_no="A-N-LOT", quantity=20)
    add_batch(db, hazardous, lot_no="A-H-LOT", quantity=20)

    response = client.post(
        "/api/v1/requests",
        headers={"X-User-Id": str(MEMBER_A)},
        json={
            "lab_id": 1,
            "items": [
                {"reagent_id": normal, "quantity": 2},
                {"reagent_id": hazardous, "quantity": 1},
            ],
            "note": "保存草稿并回读",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "draft"
    assert body["requester_id"] == MEMBER_A
    assert body["lab_id"] == 1
    assert body["note"] == "保存草稿并回读"
    assert [(item["reagent_id"], item["requested_qty"], item["issued_qty"]) for item in body["items"]] == [
        (normal, 2, 0),
        (hazardous, 1, 0),
    ]
    retrieved = get_request(client, MEMBER_A, body["id"])
    assert retrieved["id"] == body["id"]
    assert retrieved["status"] == "draft"
    assert retrieved["note"] == "保存草稿并回读"
    assert [
        (item["reagent_id"], item["requested_qty"], item["issued_qty"])
        for item in retrieved["items"]
    ] == [(normal, 2, 0), (hazardous, 1, 0)]


def test_a2_normal_submit_becomes_approved_without_review(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="A-N-02")
    add_batch(db, reagent, quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 2)])
    response = submit(client, MEMBER_A, created["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved"
    assert body["reviewed_by"] is None
    assert body["submitted_at"] is not None


def test_a3_hazardous_submit_enters_pending_review(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="A-H-03", hazardous=True)
    add_batch(db, reagent, quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 1)])
    response = submit(client, MEMBER_A, created["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "pending_review"
    assert body["reviewed_by"] is None
    assert body["reviewed_at"] is None


def test_a4_approved_request_waits_for_storekeeper_issue(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="A-N-04")
    batch = add_batch(db, reagent, quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 3)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200
    body = get_request(client, MEMBER_A, created["id"])
    assert body["status"] == "approved"
    assert body["items"][0]["issued_qty"] == 0
    assert db.execute("SELECT quantity FROM batches WHERE id = %s", (batch,)).fetchone()[0] == 10
    assert db.execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 0


def test_a5_rejected_request_returns_to_draft_and_can_be_resubmitted(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="A-H-05", hazardous=True)
    add_batch(db, reagent, quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 1)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    rejected = review(client, APPROVER_A, created["id"], "reject")
    assert rejected.status_code == 200, rejected.text
    rejected_body = rejected.json()
    assert rejected_body["status"] == "draft"
    assert rejected_body["rejection_reason"] == "验证复核"
    assert rejected_body["reviewed_by"] == APPROVER_A

    patched = client.patch(
        f"/api/v1/requests/{created['id']}",
        headers={"X-User-Id": str(MEMBER_A)},
        json={"items": [{"reagent_id": reagent, "quantity": 2}]},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["status"] == "draft"
    assert patched.json()["items"][0]["requested_qty"] == 2

    resubmitted = submit(client, MEMBER_A, created["id"])
    assert resubmitted.status_code == 200, resubmitted.text
    assert resubmitted.json()["status"] == "pending_review"
    assert resubmitted.json()["reviewed_by"] is None
    assert resubmitted.json()["rejection_reason"] is None

    approved = review(client, APPROVER_B, created["id"], "approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert approved.json()["reviewed_by"] == APPROVER_B


def test_a6_received_request_is_locked_for_every_mutation(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="A-N-06")
    add_batch(db, reagent, quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 2)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200
    assert issue(client, KEEPER_A, created["id"]).status_code == 200
    received = receive(client, MEMBER_A, created["id"])
    assert received.status_code == 200, received.text
    assert received.json()["status"] == "received"
    assert received.json()["signed_by"] == MEMBER_A

    patch_response = client.patch(
        f"/api/v1/requests/{created['id']}",
        headers={"X-User-Id": str(MEMBER_A)},
        json={"note": "签收后修改"},
    )
    assert_error(patch_response, 409, "request_locked")
    assert_error(submit(client, MEMBER_A, created["id"]), 409, "request_locked")
    assert_error(
        review(client, APPROVER_A, created["id"], "approve"), 409, "request_locked"
    )
    assert_error(
        client.post(
            f"/api/v1/requests/{created['id']}/limit-overrides",
            headers={"X-User-Id": str(APPROVER_A)},
            json={"reagent_id": reagent, "approved_quantity": 2, "comment": "签收后"},
        ),
        409,
        "request_locked",
    )
    assert_error(issue(client, KEEPER_A, created["id"]), 409, "request_locked")
    assert_error(receive(client, MEMBER_A, created["id"]), 409, "request_locked")


def test_a7_patch_and_submit_are_owner_only_and_draft_only(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="A-N-07")
    add_batch(db, reagent, quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 2)], note="原始备注")

    foreign_patch = client.patch(
        f"/api/v1/requests/{created['id']}",
        headers={"X-User-Id": str(MEMBER_B)},
        json={"note": "非本人修改"},
    )
    assert_error(foreign_patch, 403, "requester_only")
    assert_error(submit(client, MEMBER_B, created["id"]), 403, "requester_only")

    own_patch = client.patch(
        f"/api/v1/requests/{created['id']}",
        headers={"X-User-Id": str(MEMBER_A)},
        json={"note": "本人修改"},
    )
    assert own_patch.status_code == 200, own_patch.text
    assert own_patch.json()["note"] == "本人修改"
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    late_patch = client.patch(
        f"/api/v1/requests/{created['id']}",
        headers={"X-User-Id": str(MEMBER_A)},
        json={"note": "提交后修改"},
    )
    assert_error(late_patch, 409, "invalid_transition")
    assert get_request(client, MEMBER_A, created["id"])["note"] == "本人修改"


def test_a8_empty_items_and_missing_fields_are_422(client: httpx.Client, db) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="A-N-08")
    add_batch(db, reagent, quantity=10)
    headers = {"X-User-Id": str(MEMBER_A)}

    empty_create = client.post(
        "/api/v1/requests", headers=headers, json={"lab_id": 1, "items": [], "note": ""}
    )
    assert empty_create.status_code == 422, empty_create.text
    missing_items = client.post(
        "/api/v1/requests", headers=headers, json={"lab_id": 1, "note": ""}
    )
    assert missing_items.status_code == 422, missing_items.text

    created = create_request(client, MEMBER_A, [(reagent, 2)])
    empty_patch = client.patch(
        f"/api/v1/requests/{created['id']}", headers=headers, json={"items": []}
    )
    assert empty_patch.status_code == 422, empty_patch.text
    missing_patch = client.patch(
        f"/api/v1/requests/{created['id']}", headers=headers, json={}
    )
    assert missing_patch.status_code == 422, missing_patch.text
    still = get_request(client, MEMBER_A, created["id"])
    assert still["status"] == "draft"
    assert still["items"][0]["requested_qty"] == 2


def test_a9_reject_with_blank_comment_keeps_nonempty_reason_and_resubmits(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="A-H-09", hazardous=True)
    add_batch(db, reagent, quantity=10)
    created = create_request(client, MEMBER_A, [(reagent, 1)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200

    rejected = client.post(
        f"/api/v1/requests/{created['id']}/review",
        headers={"X-User-Id": str(APPROVER_A)},
        json={"decision": "reject", "comment": "   "},
    )
    assert rejected.status_code == 200, rejected.text
    body = rejected.json()
    assert body["status"] == "draft"
    assert isinstance(body["rejection_reason"], str)
    assert body["rejection_reason"].strip()
    assert body["reviewed_by"] == APPROVER_A
    assert body["reviewed_at"] is not None

    resubmitted = submit(client, MEMBER_A, created["id"])
    assert resubmitted.status_code == 200, resubmitted.text
    assert resubmitted.json()["status"] == "pending_review"
    assert resubmitted.json()["reviewed_by"] is None
    assert resubmitted.json()["rejection_reason"] is None
    approved = review(client, APPROVER_B, created["id"], "approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
