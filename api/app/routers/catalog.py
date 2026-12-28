from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_actor
from ..models import Reagent, User
from ..serializers import reagent_out, user_out
from ..services import catalog

router = APIRouter(prefix="/api/v1", tags=["catalog"])


@router.get("/users")
def list_users(db: Session = Depends(get_db)) -> dict:
    users = list(db.scalars(select(User).order_by(User.id)).all())
    return {"items": [user_out(user) for user in users]}


@router.get("/reagents")
def list_reagents(
    category: str | None = Query(default=None),
    hazardous: bool | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_actor),
) -> dict:
    stmt = select(Reagent)
    if category:
        stmt = stmt.where(Reagent.category == category)
    if hazardous is not None:
        stmt = stmt.where(Reagent.is_hazardous == hazardous)
    if q:
        stmt = stmt.where(Reagent.name.contains(q) | Reagent.code.contains(q))
    all_rows = list(db.scalars(stmt.order_by(Reagent.id)).all())
    start = (page - 1) * page_size
    page_rows = all_rows[start : start + page_size]
    return {
        "items": [reagent_out(item) for item in page_rows],
        "total": len(all_rows),
        "page": page,
        "page_size": page_size,
        "has_next": start + page_size < len(all_rows),
    }


@router.get("/inventory")
def get_inventory(
    db: Session = Depends(get_db),
    _actor: User = Depends(get_actor),
) -> dict:
    return {"items": catalog.inventory(db)}


@router.get("/alerts/expiry")
def get_expiry_alerts(
    horizon_days: int = Query(default=30, ge=1, le=90),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_actor),
) -> dict:
    return catalog.expiry_alerts(db, horizon_days)
