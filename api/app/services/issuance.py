"""Baseline request workflow.

The existing application moves a request through its happy path. Stock,
review, daily-limit and expiry controls are completed by the task solution.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from ..errors import api_error
from ..models import (
    Batch,
    IssuanceRequest,
    Lab,
    LimitOverride,
    Reagent,
    RequestItem,
    StockLedger,
    User,
)
from ..schemas import IssueIn, ItemIn, LimitOverrideIn, RequestCreate, RequestPatch, ReviewIn


def _load(request_id: int, db: Session) -> IssuanceRequest:
    stmt = (
        select(IssuanceRequest)
        .where(IssuanceRequest.id == request_id)
        .options(
            selectinload(IssuanceRequest.items).selectinload(RequestItem.reagent),
            selectinload(IssuanceRequest.requester),
            selectinload(IssuanceRequest.lab),
            selectinload(IssuanceRequest.limit_overrides),
        )
    )
    request = db.execute(stmt).scalar_one_or_none()
    if request is None:
        raise api_error(404, "request_not_found", "领用申请不存在")
    return request


def load_request(db: Session, request_id: int) -> IssuanceRequest:
    return _load(request_id, db)


def _validate_reagents(db: Session, items: list[ItemIn]) -> None:
    ids = {item.reagent_id for item in items}
    found = set(db.scalars(select(Reagent.id).where(Reagent.id.in_(ids))).all())
    missing = sorted(ids - found)
    if missing:
        raise api_error(422, "unknown_reagent", "试剂不存在", reagent_ids=missing)


def create_request(db: Session, actor: User, data: RequestCreate) -> IssuanceRequest:
    if db.get(Lab, data.lab_id) is None:
        raise api_error(422, "unknown_lab", "实验室不存在")
    _validate_reagents(db, data.items)
    request = IssuanceRequest(
        requester_id=actor.id,
        lab_id=data.lab_id,
        status="draft",
        note=data.note,
    )
    for item in data.items:
        request.items.append(RequestItem(reagent_id=item.reagent_id, requested_qty=item.quantity, issued_qty=0))
    db.add(request)
    db.commit()
    return _load(request.id, db)


def patch_request(db: Session, actor: User, request_id: int, data: RequestPatch) -> IssuanceRequest:
    request = _load(request_id, db)
    if request.requester_id != actor.id:
        raise api_error(403, "requester_only", "只有申请人可以修改草稿")
    if request.status != "draft":
        raise api_error(409, "invalid_transition", "只有草稿可以修改")
    if data.items is not None:
        _validate_reagents(db, data.items)
        for item in list(request.items):
            db.delete(item)
        db.flush()
        for item in data.items:
            request.items.append(RequestItem(reagent_id=item.reagent_id, requested_qty=item.quantity, issued_qty=0))
    if data.note is not None:
        request.note = data.note
    db.commit()
    return _load(request.id, db)


def submit_request(db: Session, actor: User, request_id: int) -> IssuanceRequest:
    request = _load(request_id, db)
    if request.requester_id != actor.id:
        raise api_error(403, "requester_only", "只有申请人可以提交")
    if request.status != "draft":
        raise api_error(409, "invalid_transition", "只有草稿可以提交")
    if not request.items:
        raise api_error(422, "empty_request", "申请单至少包含一项试剂")
    request.status = "approved"
    request.submitted_at = datetime.now(timezone.utc)
    request.reviewed_by = None
    request.reviewed_at = None
    request.rejection_reason = None
    db.commit()
    return _load(request.id, db)


def review_request(db: Session, actor: User, request_id: int, data: ReviewIn) -> IssuanceRequest:
    request = _load(request_id, db)
    request.reviewed_by = actor.id
    request.reviewed_at = datetime.now(timezone.utc)
    if data.decision == "approve":
        request.status = "approved"
        request.rejection_reason = None
    else:
        request.status = "rejected"
        request.rejection_reason = data.comment.strip() or "复核未通过"
    db.commit()
    return _load(request.id, db)


def add_limit_override(db: Session, actor: User, request_id: int, data: LimitOverrideIn) -> IssuanceRequest:
    raise api_error(404, "not_implemented", "限量特批尚未实现")


def issue_request(
    db: Session, actor: User, request_id: int, data: IssueIn | None = None
) -> IssuanceRequest:
    request = _load(request_id, db)
    if actor.role != "storekeeper":
        raise api_error(403, "storekeeper_required", "只有库管可以发放")
    if request.status != "approved":
        raise api_error(409, "invalid_transition", "只有复核通过的申请可以发放")
    now = datetime.now(timezone.utc)
    for item in sorted(request.items, key=lambda row: row.reagent_id):
        remaining = item.requested_qty - item.issued_qty
        if remaining <= 0:
            continue
        batches = list(
            db.scalars(
                select(Batch)
                .where(Batch.reagent_id == item.reagent_id, Batch.quantity > 0)
                .order_by(Batch.id)
            ).all()
        )
        for index, batch in enumerate(batches):
            if remaining <= 0:
                break
            before = batch.quantity
            take = remaining if index == len(batches) - 1 else min(remaining, before)
            db.execute(
                update(Batch)
                .where(Batch.id == batch.id)
                .values(quantity=Batch.quantity - take)
            )
            db.add(
                StockLedger(
                    request_id=request.id,
                    reagent_id=item.reagent_id,
                    batch_id=batch.id,
                    actor_id=actor.id,
                    delta=-take,
                    balance_after=before,
                    created_at=now,
                )
            )
            item.issued_qty += take
            remaining -= take
        if remaining > 0:
            raise api_error(409, "insufficient_stock", "可用库存不足", reagent_id=item.reagent_id)
    request.status = "issued"
    request.issued_at = now
    db.commit()
    return _load(request.id, db)


def receive_request(db: Session, actor: User, request_id: int) -> IssuanceRequest:
    request = _load(request_id, db)
    if request.requester_id != actor.id:
        raise api_error(403, "requester_only", "只有申请人可以签收")
    if request.status not in ("approved", "partially_issued", "issued"):
        raise api_error(409, "invalid_transition", "当前状态不能签收")
    request.status = "received"
    request.received_at = datetime.now(timezone.utc)
    request.signed_by = actor.id
    db.commit()
    return _load(request.id, db)


def list_requests(
    db: Session,
    *,
    status: str | None,
    requester_id: int | None,
    lab_id: int | None,
    page: int,
    page_size: int,
) -> tuple[list[IssuanceRequest], int]:
    filters = []
    if status:
        filters.append(IssuanceRequest.status == status)
    if requester_id is not None:
        filters.append(IssuanceRequest.requester_id == requester_id)
    if lab_id is not None:
        filters.append(IssuanceRequest.lab_id == lab_id)
    total = int(
        db.execute(select(func.count()).select_from(IssuanceRequest).where(*filters)).scalar_one()
    )
    stmt = (
        select(IssuanceRequest)
        .where(*filters)
        .options(
            selectinload(IssuanceRequest.items).selectinload(RequestItem.reagent),
            selectinload(IssuanceRequest.requester),
            selectinload(IssuanceRequest.lab),
            selectinload(IssuanceRequest.limit_overrides),
        )
        .order_by(IssuanceRequest.created_at.desc(), IssuanceRequest.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = list(db.scalars(stmt).all())
    return items, total
