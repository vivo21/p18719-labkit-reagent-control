from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import Batch, Reagent
from ..serializers import batch_out, reagent_out


def today_utc():
    return datetime.now(timezone.utc).date()


def inventory(db: Session) -> list[dict]:
    today = today_utc()
    reagents = list(
        db.scalars(select(Reagent).options(selectinload(Reagent.batches)).order_by(Reagent.id)).all()
    )
    rows: list[dict] = []
    for reagent in reagents:
        batches = sorted(reagent.batches, key=lambda row: (row.expiry_date, row.id))
        batch_rows = []
        available = 0
        expired_quantity = 0
        on_hand = 0
        for batch in batches:
            days_left = (batch.expiry_date - today).days
            expired = days_left < 0
            if expired:
                expired_quantity += batch.quantity
            elif batch.quantity > 0:
                available += batch.quantity
            on_hand += batch.quantity
            batch_rows.append(batch_out(batch, days_left, expired))
        row = reagent_out(reagent)
        row.update(
            {
                "on_hand": on_hand,
                "available_quantity": available,
                "expired_quantity": expired_quantity,
                "batches": batch_rows,
            }
        )
        rows.append(row)
    return rows


def expiry_alerts(db: Session, horizon_days: int) -> dict:
    today = today_utc()
    horizon_end = today + timedelta(days=horizon_days)
    rows = db.execute(
        select(Batch, Reagent)
        .join(Reagent, Reagent.id == Batch.reagent_id)
        .where(Batch.quantity > 0, Batch.expiry_date <= horizon_end)
        .order_by(Batch.expiry_date, Batch.id)
    ).all()
    items = []
    for batch, reagent in rows:
        days_left = (batch.expiry_date - today).days
        items.append(
            {
                "batch_id": batch.id,
                "reagent_id": reagent.id,
                "reagent_code": reagent.code,
                "reagent_name": reagent.name,
                "lot_no": batch.lot_no,
                "expiry_date": batch.expiry_date.isoformat(),
                "days_left": days_left,
                "quantity": batch.quantity,
                "severity": "warning",
            }
        )
    return {"today": today.isoformat(), "horizon_days": horizon_days, "items": items}
