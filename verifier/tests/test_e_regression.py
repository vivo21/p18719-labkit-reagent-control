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
    day_offset,
    issue,
    seed_people,
    submit,
    today_utc,
)


def test_e3_request_list_status_filter_and_stable_pagination(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="E-N-03")
    add_batch(db, reagent, quantity=20)
    for index in range(5):
        actor = MEMBER_A if index in (0, 1, 3) else MEMBER_B
        create_request(client, actor, [(reagent, 1)], note=f"列表申请 {index + 1}")
    fourth = client.get(
        "/api/v1/requests?page=1&page_size=100",
        headers={"X-User-Id": str(MEMBER_A)},
    ).json()["items"][1]["id"]
    assert submit(client, MEMBER_A, fourth).status_code == 200

    seen: list[int] = []
    for page in (1, 2, 3):
        response = client.get(
            f"/api/v1/requests?page={page}&page_size=2",
            headers={"X-User-Id": str(MEMBER_A)},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["total"] == 5
        assert body["page"] == page
        assert body["page_size"] == 2
        assert body["has_next"] is (page < 3)
        seen.extend(item["id"] for item in body["items"])
    assert seen == [5, 4, 3, 2, 1]

    approved = client.get(
        "/api/v1/requests?status=approved&page_size=5",
        headers={"X-User-Id": str(MEMBER_A)},
    ).json()
    assert approved["total"] == 1
    assert [item["id"] for item in approved["items"]] == [fourth]

    by_requester = client.get(
        f"/api/v1/requests?requester_id={MEMBER_B}&page_size=5",
        headers={"X-User-Id": str(MEMBER_A)},
    ).json()
    assert by_requester["total"] == 2
    assert [item["requester_id"] for item in by_requester["items"]] == [MEMBER_B, MEMBER_B]
    drafts = client.get(
        f"/api/v1/requests?status=draft&requester_id={MEMBER_B}&page_size=5",
        headers={"X-User-Id": str(MEMBER_A)},
    ).json()
    assert drafts["total"] == 2


def test_e4_conflicts_are_409_and_validation_errors_are_422(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="E-N-04", daily_limit=100)
    add_batch(db, reagent, quantity=1)
    headers = {"X-User-Id": str(MEMBER_A)}

    invalid_qty = client.post(
        "/api/v1/requests",
        headers=headers,
        json={"lab_id": 1, "items": [{"reagent_id": reagent, "quantity": 0}], "note": ""},
    )
    assert invalid_qty.status_code == 422
    duplicate = client.post(
        "/api/v1/requests",
        headers=headers,
        json={
            "lab_id": 1,
            "items": [
                {"reagent_id": reagent, "quantity": 1},
                {"reagent_id": reagent, "quantity": 1},
            ],
            "note": "",
        },
    )
    assert duplicate.status_code == 422

    created = create_request(client, MEMBER_A, [(reagent, 2)])
    assert submit(client, MEMBER_A, created["id"]).status_code == 200
    assert_error(submit(client, MEMBER_A, created["id"]), 409, "invalid_transition")
    missing = client.get("/api/v1/requests/999999", headers=headers)
    assert_error(missing, 404, "request_not_found")
    assert_error(issue(client, KEEPER_A, created["id"]), 409, "insufficient_stock")


def test_e5_inventory_splits_available_and_expired_quantities(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="E-N-05")
    expired = add_batch(db, reagent, lot_no="E", expiry=day_offset(-1), quantity=5)
    today = add_batch(db, reagent, lot_no="T", expiry=today_utc(), quantity=3)
    future = add_batch(db, reagent, lot_no="F", expiry=day_offset(10), quantity=4)
    empty = add_batch(db, reagent, lot_no="Z", expiry=day_offset(5), quantity=0)

    response = client.get("/api/v1/inventory", headers={"X-User-Id": str(MEMBER_A)})
    assert response.status_code == 200, response.text
    rows = [row for row in response.json()["items"] if row["id"] == reagent]
    assert len(rows) == 1
    row = rows[0]
    assert row["available_quantity"] == 7
    assert row["expired_quantity"] == 5
    assert row["on_hand"] == 12
    assert [batch["id"] for batch in row["batches"]] == [expired, today, empty, future]
    assert row["batches"][0]["expired"] is True
    assert row["batches"][1]["expired"] is False


def test_e6_pagination_bounds_and_same_timestamp_tie_break(
    client: httpx.Client, db
) -> None:
    seed_people(db)
    reagent = add_reagent(db, code="E-N-06")
    for index in range(3):
        create_request(client, MEMBER_A, [(reagent, 1)], note=f"并列 {index + 1}")
    db.execute(
        "UPDATE issuance_requests SET created_at = %s",
        ("2026-12-28T00:00:00+00:00",),
    )
    headers = {"X-User-Id": str(MEMBER_A)}
    first = client.get("/api/v1/requests?page=1&page_size=2", headers=headers)
    assert first.status_code == 200, first.text
    assert [row["id"] for row in first.json()["items"]] == [3, 2]
    assert first.json()["has_next"] is True
    second = client.get("/api/v1/requests?page=2&page_size=2", headers=headers)
    assert second.status_code == 200, second.text
    assert [row["id"] for row in second.json()["items"]] == [1]
    assert second.json()["has_next"] is False
    for query in ("page=0", "page_size=0", "page_size=101"):
        invalid = client.get(f"/api/v1/requests?{query}", headers=headers)
        assert invalid.status_code == 422, invalid.text


def test_e7_authentication_and_public_endpoints(client: httpx.Client, db) -> None:
    seed_people(db)
    add_reagent(db, code="E-N-07")
    assert_error(client.get("/api/v1/requests"), 401, "unauthenticated")
    assert_error(
        client.get("/api/v1/requests", headers={"X-User-Id": "99999"}),
        401,
        "unauthenticated",
    )
    assert client.get("/api/v1/reagents").status_code == 401
    assert client.get("/api/v1/alerts/expiry").status_code == 401
    assert client.get("/api/v1/users").status_code == 200
    assert client.get("/api/v1/health").status_code == 200
