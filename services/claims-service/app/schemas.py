from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: str = Field(min_length=1, max_length=36)
    claim_type: str = Field(min_length=2, max_length=40)
    incident_date: date
    amount: float = Field(gt=0, le=100_000_000)
    description: str = Field(min_length=10, max_length=2000)


class ClaimTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["UNDER_REVIEW", "APPROVED", "REJECTED", "SETTLED"]
    note: str | None = Field(default=None, max_length=1000)
    approved_amount: float | None = Field(default=None, gt=0)


class ClaimOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    claim_number: str
    owner_id: str
    policy_id: str
    policy_number: str
    category: str
    claim_type: str
    incident_date: date
    description: str
    amount_claimed: float
    approved_amount: float | None
    status: str
    decision_note: str | None
    history: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime


class ClaimTypesOut(BaseModel):
    category: str
    claim_types: list[str]
