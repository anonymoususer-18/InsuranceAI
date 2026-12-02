from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # amount is never accepted from the client

    policy_id: str = Field(min_length=1, max_length=36)


class PaymentConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: Literal["card", "upi", "netbanking"]
    instrument_token: str = Field(min_length=3, max_length=80)


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    policy_id: str
    policy_number: str
    amount: float
    currency: str
    status: str
    method: str | None
    instrument_masked: str | None
    provider_ref: str | None
    failure_reason: str | None
    attempts: int
    policy_activated: bool
    created_at: datetime
    updated_at: datetime
