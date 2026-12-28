"""Deterministic synthetic seed data for labkit.

Counts: 6 labs, 20 users (13 members, 4 storekeepers, 3 qualified reviewers),
40 ordinary reagents + 12 hazardous reagents, 120 batches and 500 historical
stock-ledger entries. No real people, laboratories or inventory are used.
"""
from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.db import get_engine, get_session_factory
from app.models import (
    Base,
    Batch,
    IssuanceRequest,
    Lab,
    Reagent,
    RequestItem,
    StockLedger,
    User,
)

SEED = 20261227


def reset_schema() -> None:
    Base.metadata.drop_all(bind=get_engine())
    Base.metadata.create_all(bind=get_engine())


def seed() -> dict[str, int]:
    rng = random.Random(SEED)
    now = datetime.now(timezone.utc)
    today = now.date()
    db = get_session_factory()()
    try:
        labs = [
            Lab(id=index, name=f"合成实验室{index}")
            for index in range(1, 7)
        ]
        db.add_all(labs)
        db.flush()

        users: list[User] = []
        for index in range(1, 14):
            users.append(
                User(
                    id=index,
                    username=f"member{index:02d}",
                    full_name=f"成员 {index:02d}",
                    role="member",
                    qualified_reviewer=False,
                    lab_id=((index - 1) % 6) + 1,
                )
            )
        for offset, index in enumerate(range(14, 18), start=1):
            users.append(
                User(
                    id=index,
                    username=f"keeper{offset:02d}",
                    full_name=f"库管 {offset:02d}",
                    role="storekeeper",
                    qualified_reviewer=False,
                    lab_id=offset,
                )
            )
        for offset, index in enumerate(range(18, 21), start=1):
            users.append(
                User(
                    id=index,
                    username=f"reviewer{offset:02d}",
                    full_name=f"审批人 {offset:02d}",
                    role="approver",
                    qualified_reviewer=True,
                    lab_id=((offset - 1) % 6) + 1,
                )
            )
        db.add_all(users)

        normal_categories = ["无机盐", "有机溶剂", "酸碱指示", "缓冲试剂", "标准品", "耗材试剂"]
        hazardous_categories = ["易燃溶剂", "氧化剂", "腐蚀品", "有毒品"]
        reagents: list[Reagent] = []
        for index in range(1, 41):
            reagents.append(
                Reagent(
                    code=f"R-{index:03d}",
                    name=f"普通试剂 {index:02d}",
                    category=normal_categories[(index - 1) % len(normal_categories)],
                    is_hazardous=False,
                    daily_limit=rng.choice([20, 30, 40, 50]),
                    unit="瓶",
                )
            )
        for index in range(1, 13):
            reagents.append(
                Reagent(
                    code=f"H-{index:03d}",
                    name=f"危化品 {index:02d}",
                    category=hazardous_categories[(index - 1) % len(hazardous_categories)],
                    is_hazardous=True,
                    daily_limit=rng.choice([5, 8, 10]),
                    unit="瓶",
                )
            )
        db.add_all(reagents)
        db.flush()

        batches: list[Batch] = []
        for index in range(120):
            if index < 10:
                expiry_offset = -rng.randint(1, 20)
            elif index < 25:
                expiry_offset = rng.randint(0, 7)
            elif index < 45:
                expiry_offset = rng.randint(8, 30)
            else:
                expiry_offset = rng.randint(31, 420)
            initial = rng.randint(80, 160)
            batches.append(
                Batch(
                    reagent_id=reagents[index % len(reagents)].id,
                    lot_no=f"LOT-{today:%Y%m}-{index + 1:03d}",
                    expiry_date=today + timedelta(days=expiry_offset),
                    initial_quantity=initial,
                    quantity=initial,
                )
            )
        db.add_all(batches)
        db.flush()

        approvers = [user for user in users if user.role == "approver"]
        members = [user for user in users if user.role == "member"]
        history = []
        for request_index in range(250):
            created_at = now - timedelta(
                days=rng.randint(1, 45),
                hours=rng.randint(0, 23),
                minutes=rng.randint(0, 59),
            )
            requester = rng.choice(members)
            history.append((created_at, request_index, requester))

        # Balance-after is written in the same order as the ledger rows. Insert
        # historical requests by their eventual ledger timestamp so a replay
        # ordered by (created_at, id) walks deductions in exactly that order.
        history.sort(key=lambda row: (row[0] + timedelta(hours=1), row[1]))
        for created_at, request_index, requester in history:
            request = IssuanceRequest(
                requester_id=requester.id,
                lab_id=requester.lab_id,
                status="issued",
                note=f"历史领用 {request_index + 1:03d}",
                created_at=created_at,
                submitted_at=created_at + timedelta(minutes=5),
                issued_at=created_at + timedelta(hours=1),
            )
            db.add(request)
            db.flush()
            for offset in range(2):
                batch = batches[(request_index * 2 + offset) % len(batches)]
                take = min(rng.randint(1, 3), max(1, batch.quantity - 1))
                batch.quantity -= take
                request.items.append(
                    RequestItem(
                        reagent_id=batch.reagent_id,
                        requested_qty=take,
                        issued_qty=take,
                    )
                )
                if batch.reagent_id > 40:
                    request.reviewed_by = rng.choice(approvers).id
                    request.reviewed_at = created_at + timedelta(minutes=20)
                db.add(
                    StockLedger(
                        request_id=request.id,
                        reagent_id=batch.reagent_id,
                        batch_id=batch.id,
                        actor_id=14,
                        delta=-take,
                        balance_after=batch.quantity,
                        created_at=created_at + timedelta(hours=1),
                    )
                )

        # Three current requests make every main workflow visible immediately.
        draft = IssuanceRequest(
            requester_id=1,
            lab_id=1,
            status="draft",
            note="今日普通试剂草稿",
            created_at=now - timedelta(minutes=25),
        )
        draft.items.append(RequestItem(reagent_id=1, requested_qty=2, issued_qty=0))
        db.add(draft)

        pending = IssuanceRequest(
            requester_id=2,
            lab_id=2,
            status="pending_review",
            note="危化品领用待复核",
            created_at=now - timedelta(minutes=18),
            submitted_at=now - timedelta(minutes=17),
        )
        pending.items.append(RequestItem(reagent_id=41, requested_qty=1, issued_qty=0))
        db.add(pending)

        approved = IssuanceRequest(
            requester_id=3,
            lab_id=3,
            status="approved",
            note="普通试剂待发放",
            created_at=now - timedelta(minutes=12),
            submitted_at=now - timedelta(minutes=11),
        )
        approved.items.append(RequestItem(reagent_id=2, requested_qty=3, issued_qty=0))
        db.add(approved)

        db.commit()
        counts = {
            "labs": int(db.scalar(select(func.count()).select_from(Lab))),
            "users": int(db.scalar(select(func.count()).select_from(User))),
            "reagents": int(db.scalar(select(func.count()).select_from(Reagent))),
            "batches": int(db.scalar(select(func.count()).select_from(Batch))),
            "requests": int(db.scalar(select(func.count()).select_from(IssuanceRequest))),
            "ledger": int(db.scalar(select(func.count()).select_from(StockLedger))),
        }
        return counts
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed synthetic labkit data")
    parser.add_argument("--reset", action="store_true", help="drop and recreate all tables first")
    args = parser.parse_args()
    if args.reset:
        reset_schema()
        counts = seed()
        print("seeded after reset:", counts)
        return
    db = get_session_factory()()
    try:
        existing = db.scalar(select(func.count()).select_from(User))
    finally:
        db.close()
    if existing:
        print("database already contains seed data; pass --reset to rebuild")
        return
    counts = seed()
    print("seeded:", counts)


if __name__ == "__main__":
    main()
