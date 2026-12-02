"""Claim review workflow and filing rules — pure functions, no I/O."""

import secrets
from datetime import date, datetime
from enum import StrEnum

from insurehub_common.utils import as_utc


class ClaimStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SETTLED = "SETTLED"
    WITHDRAWN = "WITHDRAWN"


S = ClaimStatus
TRANSITIONS: dict[ClaimStatus, set[ClaimStatus]] = {
    S.SUBMITTED: {S.UNDER_REVIEW, S.REJECTED, S.WITHDRAWN},
    S.UNDER_REVIEW: {S.APPROVED, S.REJECTED},
    S.APPROVED: {S.SETTLED},
    S.REJECTED: set(),
    S.SETTLED: set(),
    S.WITHDRAWN: set(),
}
OPEN_STATUSES = {S.SUBMITTED, S.UNDER_REVIEW}
PAYABLE_STATUSES = {S.APPROVED, S.SETTLED}

CLAIM_TYPES: dict[str, set[str]] = {
    "health": {"hospitalisation", "day_care", "pre_post_hospitalisation"},
    "life": {"death"},
    "motor": {"accident_damage", "theft", "third_party"},
    "travel": {"medical_emergency", "baggage_loss", "trip_cancellation", "flight_delay"},
}


class ClaimRuleError(Exception):
    """A business rule rejected the request; `code` is the stable API error string."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def assert_transition(current: str, target: ClaimStatus) -> None:
    if target not in TRANSITIONS[ClaimStatus(current)]:
        raise ClaimRuleError("invalid_status_transition")


def validate_decision(
    target: ClaimStatus, amount_claimed: float, approved_amount: float | None, note: str | None
) -> None:
    if target == S.APPROVED:
        if approved_amount is None or approved_amount <= 0:
            raise ClaimRuleError("approved_amount_required")
        if approved_amount > amount_claimed:
            raise ClaimRuleError("approved_amount_exceeds_claim")
    if target == S.REJECTED and not (note and note.strip()):
        raise ClaimRuleError("rejection_reason_required")


def validate_claim_type(category: str, claim_type: str) -> None:
    if claim_type not in CLAIM_TYPES.get(category, set()):
        raise ClaimRuleError("claim_type_not_valid_for_policy")


def validate_incident_date(
    incident: date, policy_start: datetime, policy_end: datetime, today: date
) -> None:
    if incident > today:
        raise ClaimRuleError("incident_in_future")
    if not as_utc(policy_start).date() <= incident <= as_utc(policy_end).date():
        raise ClaimRuleError("incident_outside_coverage")


def committed_amount(claims: list[tuple[str, float, float | None]]) -> float:
    """Cover already used: open claims at claimed value, payable claims at approved value."""
    total = 0.0
    for status, claimed, approved in claims:
        if status in OPEN_STATUSES:
            total += claimed
        elif status in PAYABLE_STATUSES:
            total += approved or 0.0
    return total


def remaining_cover(cover_amount: float, claims: list[tuple[str, float, float | None]]) -> float:
    return max(0.0, cover_amount - committed_amount(claims))


def new_claim_number(now: datetime) -> str:
    return f"CLM-{now.year}-{secrets.token_hex(4).upper()}"
