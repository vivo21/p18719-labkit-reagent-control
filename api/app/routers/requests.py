from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_actor
from ..models import User
from ..schemas import IssueIn, LimitOverrideIn, RequestCreate, RequestPatch, ReviewIn
from ..serializers import request_out
from ..services import issuance

router = APIRouter(prefix="/api/v1/requests", tags=["requests"])


@router.get("")
def list_requests(
    status: str | None = Query(default=None),
    requester_id: int | None = Query(default=None),
    lab_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_actor),
) -> dict:
    items, total = issuance.list_requests(
        db,
        status=status,
        requester_id=requester_id,
        lab_id=lab_id,
        page=page,
        page_size=page_size,
    )
    return {
        "items": [request_out(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "has_next": page * page_size < total,
    }


@router.post("", status_code=201)
def create_request(
    data: RequestCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(get_actor),
) -> dict:
    return request_out(issuance.create_request(db, actor, data))


@router.get("/{request_id}")
def get_request(
    request_id: int,
    db: Session = Depends(get_db),
    _actor: User = Depends(get_actor),
) -> dict:
    return request_out(issuance.load_request(db, request_id))


@router.patch("/{request_id}")
def patch_request(
    request_id: int,
    data: RequestPatch,
    db: Session = Depends(get_db),
    actor: User = Depends(get_actor),
) -> dict:
    return request_out(issuance.patch_request(db, actor, request_id, data))


@router.post("/{request_id}/submit")
def submit_request(
    request_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_actor),
) -> dict:
    return request_out(issuance.submit_request(db, actor, request_id))


@router.post("/{request_id}/review")
def review_request(
    request_id: int,
    data: ReviewIn,
    db: Session = Depends(get_db),
    actor: User = Depends(get_actor),
) -> dict:
    return request_out(issuance.review_request(db, actor, request_id, data))


@router.post("/{request_id}/limit-overrides", status_code=201)
def add_limit_override(
    request_id: int,
    data: LimitOverrideIn,
    db: Session = Depends(get_db),
    actor: User = Depends(get_actor),
) -> dict:
    return request_out(issuance.add_limit_override(db, actor, request_id, data))


@router.post("/{request_id}/issue")
def issue_request(
    request_id: int,
    data: IssueIn | None = None,
    db: Session = Depends(get_db),
    actor: User = Depends(get_actor),
) -> dict:
    return request_out(issuance.issue_request(db, actor, request_id, data))


@router.post("/{request_id}/receive")
def receive_request(
    request_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(get_actor),
) -> dict:
    return request_out(issuance.receive_request(db, actor, request_id))
