from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Lab(Base):
    __tablename__ = "labs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    qualified_reviewer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), nullable=False, index=True)

    lab: Mapped[Lab] = relationship()


class Reagent(Base):
    __tablename__ = "reagents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    is_hazardous: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    daily_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="瓶")

    batches: Mapped[list["Batch"]] = relationship(back_populates="reagent")


class Batch(Base):
    __tablename__ = "batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reagent_id: Mapped[int] = mapped_column(ForeignKey("reagents.id"), nullable=False, index=True)
    lot_no: Mapped[str] = mapped_column(String(50), nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    initial_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)

    reagent: Mapped[Reagent] = relationship(back_populates="batches")


class IssuanceRequest(Base):
    __tablename__ = "issuance_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft", index=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    signed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    requester: Mapped[User] = relationship(foreign_keys=[requester_id])
    lab: Mapped[Lab] = relationship()
    reviewer: Mapped[User | None] = relationship(foreign_keys=[reviewed_by])
    signer: Mapped[User | None] = relationship(foreign_keys=[signed_by])
    items: Mapped[list["RequestItem"]] = relationship(
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="RequestItem.reagent_id",
    )
    limit_overrides: Mapped[list["LimitOverride"]] = relationship(
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="LimitOverride.id",
    )


class RequestItem(Base):
    __tablename__ = "request_items"
    __table_args__ = (UniqueConstraint("request_id", "reagent_id", name="uq_request_reagent"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("issuance_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reagent_id: Mapped[int] = mapped_column(ForeignKey("reagents.id"), nullable=False, index=True)
    requested_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    issued_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    request: Mapped[IssuanceRequest] = relationship(back_populates="items")
    reagent: Mapped[Reagent] = relationship()


class LimitOverride(Base):
    __tablename__ = "limit_overrides"
    __table_args__ = (UniqueConstraint("request_id", "reagent_id", name="uq_override_request_reagent"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("issuance_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reagent_id: Mapped[int] = mapped_column(ForeignKey("reagents.id"), nullable=False)
    approved_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    approver_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    request: Mapped[IssuanceRequest] = relationship(back_populates="limit_overrides")
    reagent: Mapped[Reagent] = relationship()
    approver: Mapped[User] = relationship()


class StockLedger(Base):
    __tablename__ = "stock_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("issuance_requests.id"), nullable=False, index=True)
    reagent_id: Mapped[int] = mapped_column(ForeignKey("reagents.id"), nullable=False, index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False, index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    request: Mapped[IssuanceRequest] = relationship()
    batch: Mapped[Batch] = relationship()
    reagent: Mapped[Reagent] = relationship()
    actor: Mapped[User] = relationship()
