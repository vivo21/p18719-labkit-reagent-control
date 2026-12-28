from __future__ import annotations

from datetime import datetime

from .models import Batch, IssuanceRequest, LimitOverride, Reagent, RequestItem, User


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def user_out(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "qualified_reviewer": user.qualified_reviewer,
        "lab_id": user.lab_id,
    }


def reagent_out(reagent: Reagent) -> dict:
    return {
        "id": reagent.id,
        "code": reagent.code,
        "name": reagent.name,
        "category": reagent.category,
        "is_hazardous": reagent.is_hazardous,
        "daily_limit": reagent.daily_limit,
        "unit": reagent.unit,
    }


def batch_out(batch: Batch, days_left: int, expired: bool) -> dict:
    return {
        "id": batch.id,
        "reagent_id": batch.reagent_id,
        "lot_no": batch.lot_no,
        "expiry_date": batch.expiry_date.isoformat(),
        "initial_quantity": batch.initial_quantity,
        "quantity": batch.quantity,
        "days_left": days_left,
        "expired": expired,
    }


def item_out(item: RequestItem) -> dict:
    return {
        "id": item.id,
        "reagent_id": item.reagent_id,
        "reagent_code": item.reagent.code,
        "reagent_name": item.reagent.name,
        "is_hazardous": item.reagent.is_hazardous,
        "unit": item.reagent.unit,
        "requested_qty": item.requested_qty,
        "issued_qty": item.issued_qty,
        "remaining_qty": item.requested_qty - item.issued_qty,
    }


def override_out(override: LimitOverride) -> dict:
    return {
        "reagent_id": override.reagent_id,
        "approved_quantity": override.approved_quantity,
        "approver_id": override.approver_id,
        "comment": override.comment,
        "created_at": iso(override.created_at),
    }


def request_out(request: IssuanceRequest) -> dict:
    return {
        "id": request.id,
        "requester_id": request.requester_id,
        "requester_name": request.requester.full_name,
        "lab_id": request.lab_id,
        "lab_name": request.lab.name,
        "status": request.status,
        "note": request.note,
        "created_at": iso(request.created_at),
        "submitted_at": iso(request.submitted_at),
        "reviewed_by": request.reviewed_by,
        "reviewed_at": iso(request.reviewed_at),
        "rejection_reason": request.rejection_reason,
        "issued_at": iso(request.issued_at),
        "received_at": iso(request.received_at),
        "signed_by": request.signed_by,
        "items": [item_out(item) for item in request.items],
        "limit_overrides": [override_out(override) for override in request.limit_overrides],
    }
