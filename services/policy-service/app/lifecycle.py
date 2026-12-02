"""Policy lifecycle state machine — the ONLY place policy status rules live."""

import secrets
from datetime import datetime, timedelta
from enum import StrEnum

from insurehub_common.utils import as_utc

FREE_LOOK_DAYS = 15


class PolicyStatus(StrEnum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    ACTIVE = "ACTIVE"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


TRANSITIONS: dict[PolicyStatus, set[PolicyStatus]] = {
    PolicyStatus.PENDING_PAYMENT: {PolicyStatus.ACTIVE, PolicyStatus.CANCELLED},
    PolicyStatus.ACTIVE: {PolicyStatus.CANCELLED, PolicyStatus.EXPIRED},
    PolicyStatus.CANCELLED: set(),
    PolicyStatus.EXPIRED: set(),
}

CATEGORY_CODES = {"health": "HLT", "life": "LIF", "motor": "MOT", "travel": "TRV"}


class InvalidTransitionError(Exception):
    def __init__(self, current: str, target: str) -> None:
        super().__init__(f"cannot move policy from {current} to {target}")
        self.current = current
        self.target = target


def assert_transition(current: str, target: PolicyStatus) -> None:
    if target not in TRANSITIONS[PolicyStatus(current)]:
        raise InvalidTransitionError(current, target)


def effective_status(status: str, end_date: datetime | None, now: datetime) -> PolicyStatus:
    """ACTIVE policies past their end date read as EXPIRED without needing a batch job."""
    if status == PolicyStatus.ACTIVE and end_date is not None and as_utc(end_date) <= now:
        return PolicyStatus.EXPIRED
    return PolicyStatus(status)


def coverage_window(now: datetime, coverage_days: int) -> tuple[datetime, datetime]:
    return now, now + timedelta(days=coverage_days)


def within_free_look(activated_at: datetime | None, now: datetime) -> bool:
    return activated_at is not None and now - as_utc(activated_at) <= timedelta(days=FREE_LOOK_DAYS)


def new_policy_number(category: str, now: datetime) -> str:
    code = CATEGORY_CODES.get(category, "GEN")
    return f"IH-{code}-{now.year}-{secrets.token_hex(4).upper()}"
