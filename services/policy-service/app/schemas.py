import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_PHONE = re.compile(r"^[6-9]\d{9}$")
Relation = Literal["spouse", "child", "parent", "sibling", "other"]


class InsuredDetails(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    date_of_birth: date
    email: EmailStr
    phone: str
    nominee_name: str | None = Field(default=None, min_length=2, max_length=120)
    nominee_relation: Relation | None = None

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value: str) -> str:
        if not _PHONE.match(value):
            raise ValueError("phone must be a 10-digit Indian mobile number")
        return value

    @field_validator("date_of_birth")
    @classmethod
    def dob_in_past(cls, value: date) -> date:
        if value >= date.today():
            raise ValueError("date_of_birth must be in the past")
        if value.year < 1920:
            raise ValueError("date_of_birth is not plausible")
        return value


class PolicyCreate(BaseModel):
    """Note: no price fields — the premium is read from quote-service server-side."""

    model_config = ConfigDict(extra="forbid")

    quote_id: str = Field(min_length=1, max_length=36)
    offer_id: str = Field(min_length=1, max_length=36)
    insured: InsuredDetails


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    policy_number: str
    owner_id: str
    status: str
    quote_id: str
    offer_id: str
    plan_id: str
    plan_name: str
    insurer_name: str
    category: str
    cover_amount: int
    base_premium: float
    gst: float
    premium: float
    coverage_days: int
    insured_name: str
    insured_dob: date
    insured_email: str
    nominee_name: str | None
    nominee_relation: str | None
    payment_id: str | None
    created_at: datetime
    activated_at: datetime | None
    start_date: datetime | None
    end_date: datetime | None
    cancelled_at: datetime | None
    within_free_look: bool = False


class ActivateRequest(BaseModel):
    payment_id: str = Field(min_length=1, max_length=36)
