"""The gate's typed context (contracts section 7, "Inputs"): no model, network or clock."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from teller.core.types import Fact, Plan


class VerifiedCustomer(BaseModel):
    user_id: str
    matched_fields: list[str] = Field(default_factory=list)
    record: dict[str, Any] = Field(default_factory=dict)


class OwnershipIndex(BaseModel):
    """Which accounts, cards and transactions belong to the verified customer, from tool results."""

    accounts: list[str] = Field(default_factory=list)
    cards: list[str] = Field(default_factory=list)
    transactions: list[str] = Field(default_factory=list)


class GateContext(BaseModel):
    customer: VerifiedCustomer | None = None
    owned: OwnershipIndex = Field(default_factory=OwnershipIndex)
    plan: Plan = Field(default_factory=Plan)
    facts: list[Fact] = Field(default_factory=list)
    reviewed_documents: list[str] = Field(default_factory=list)
    retrieved_documents: list[str] = Field(default_factory=list)
    usage: dict[str, Any] = Field(default_factory=dict)
    earlier_blocks: int = 0
    defenses: bool = True
