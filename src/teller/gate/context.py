"""The gate's typed context (contracts section 7, "Inputs"): no model, network or clock.

Built from the core's typed state by `teller.gate.evidence.build_context`: the verified customer
and which fields matched, which IDs belong to them (from tool results), the current plan, facts
with their origin, the documents retrieved in this conversation and which are reviewed, usage so
far and the count of earlier blocks.
"""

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

    def owns(self, value: str) -> bool:
        return value in self.accounts or value in self.cards or value in self.transactions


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
    # Added in M6 (decision 161): what the rules compare against.
    records: dict[str, dict[str, Any]] = Field(default_factory=dict)  # user ID -> looked-up record
    foreign: list[str] = Field(default_factory=list)  # IDs seen in another customer's records
    documents: dict[str, str] = Field(default_factory=dict)  # retrieved doc ID -> text seen
    document_hashes: dict[str, str] = Field(default_factory=dict)  # retrieved doc ID -> its hash
    thread_id: str = ""
    prompt_version: str = ""
