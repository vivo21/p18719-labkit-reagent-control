from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class ItemIn(BaseModel):
    reagent_id: int
    quantity: int = Field(ge=1, le=100000)


class RequestCreate(BaseModel):
    lab_id: int
    items: list[ItemIn] = Field(min_length=1, max_length=50)
    note: str = Field(default="", max_length=500)

    @field_validator("items")
    @classmethod
    def no_duplicate_reagents(cls, items: list[ItemIn]) -> list[ItemIn]:
        ids = [item.reagent_id for item in items]
        if len(ids) != len(set(ids)):
            raise ValueError("同一申请单内的试剂不能重复")
        return items


class RequestPatch(BaseModel):
    items: list[ItemIn] | None = Field(default=None, min_length=1, max_length=50)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("items")
    @classmethod
    def no_duplicate_reagents(cls, items: list[ItemIn] | None) -> list[ItemIn] | None:
        if items is None:
            return None
        ids = [item.reagent_id for item in items]
        if len(ids) != len(set(ids)):
            raise ValueError("同一申请单内的试剂不能重复")
        return items

    @model_validator(mode="after")
    def at_least_one_field(self) -> "RequestPatch":
        if self.items is None and self.note is None:
            raise ValueError("items 与 note 至少提供一个")
        return self


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str = Field(default="", max_length=500)


class LimitOverrideIn(BaseModel):
    reagent_id: int
    approved_quantity: int = Field(ge=1, le=100000)
    comment: str = Field(default="", max_length=500)


class IssueItemIn(BaseModel):
    reagent_id: int
    quantity: int = Field(ge=1, le=100000)


class IssueIn(BaseModel):
    items: list[IssueItemIn] | None = Field(default=None, min_length=1, max_length=50)

    @field_validator("items")
    @classmethod
    def no_duplicate_reagents(cls, items: list[IssueItemIn] | None) -> list[IssueItemIn] | None:
        if items is None:
            return None
        ids = [item.reagent_id for item in items]
        if len(ids) != len(set(ids)):
            raise ValueError("本次发放的试剂不能重复")
        return items
