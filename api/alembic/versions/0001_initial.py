"""initial labkit schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-28
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "labs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.UniqueConstraint("name", name="uq_labs_name"),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("full_name", sa.String(length=80), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("qualified_reviewer", sa.Boolean(), nullable=False),
        sa.Column("lab_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["lab_id"], ["labs.id"]),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )
    op.create_index("ix_users_lab_id", "users", ["lab_id"])
    op.create_table(
        "reagents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("is_hazardous", sa.Boolean(), nullable=False),
        sa.Column("daily_limit", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(length=20), nullable=False),
        sa.UniqueConstraint("code", name="uq_reagents_code"),
    )
    op.create_table(
        "batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reagent_id", sa.Integer(), nullable=False),
        sa.Column("lot_no", sa.String(length=50), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=False),
        sa.Column("initial_quantity", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["reagent_id"], ["reagents.id"]),
    )
    op.create_index("ix_batches_reagent_id", "batches", ["reagent_id"])
    op.create_index("ix_batches_expiry_date", "batches", ["expiry_date"])
    op.create_table(
        "issuance_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("requester_id", sa.Integer(), nullable=False),
        sa.Column("lab_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("signed_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["requester_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["lab_id"], ["labs.id"]),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["signed_by"], ["users.id"]),
    )
    op.create_index("ix_issuance_requests_requester_id", "issuance_requests", ["requester_id"])
    op.create_index("ix_issuance_requests_lab_id", "issuance_requests", ["lab_id"])
    op.create_index("ix_issuance_requests_status", "issuance_requests", ["status"])
    op.create_index("ix_issuance_requests_created_at", "issuance_requests", ["created_at"])
    op.create_table(
        "request_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("reagent_id", sa.Integer(), nullable=False),
        sa.Column("requested_qty", sa.Integer(), nullable=False),
        sa.Column("issued_qty", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["request_id"], ["issuance_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reagent_id"], ["reagents.id"]),
        sa.UniqueConstraint("request_id", "reagent_id", name="uq_request_reagent"),
    )
    op.create_index("ix_request_items_request_id", "request_items", ["request_id"])
    op.create_index("ix_request_items_reagent_id", "request_items", ["reagent_id"])
    op.create_table(
        "limit_overrides",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("reagent_id", sa.Integer(), nullable=False),
        sa.Column("approved_quantity", sa.Integer(), nullable=False),
        sa.Column("approver_id", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["request_id"], ["issuance_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reagent_id"], ["reagents.id"]),
        sa.ForeignKeyConstraint(["approver_id"], ["users.id"]),
        sa.UniqueConstraint("request_id", "reagent_id", name="uq_override_request_reagent"),
    )
    op.create_index("ix_limit_overrides_request_id", "limit_overrides", ["request_id"])
    op.create_table(
        "stock_ledger",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("reagent_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("balance_after", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["request_id"], ["issuance_requests.id"]),
        sa.ForeignKeyConstraint(["reagent_id"], ["reagents.id"]),
        sa.ForeignKeyConstraint(["batch_id"], ["batches.id"]),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
    )
    op.create_index("ix_stock_ledger_request_id", "stock_ledger", ["request_id"])
    op.create_index("ix_stock_ledger_reagent_id", "stock_ledger", ["reagent_id"])
    op.create_index("ix_stock_ledger_batch_id", "stock_ledger", ["batch_id"])
    op.create_index("ix_stock_ledger_created_at", "stock_ledger", ["created_at"])


def downgrade() -> None:
    op.drop_table("stock_ledger")
    op.drop_table("limit_overrides")
    op.drop_table("request_items")
    op.drop_table("issuance_requests")
    op.drop_table("batches")
    op.drop_table("reagents")
    op.drop_table("users")
    op.drop_table("labs")
