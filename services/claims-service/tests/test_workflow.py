from datetime import date, timedelta

import pytest

from app.workflow import (
    ClaimRuleError,
    ClaimStatus,
    assert_transition,
    committed_amount,
    new_claim_number,
    remaining_cover,
    validate_claim_type,
    validate_decision,
    validate_incident_date,
)
from insurehub_common.utils import utcnow

S = ClaimStatus


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (S.SUBMITTED, S.UNDER_REVIEW),
        (S.SUBMITTED, S.REJECTED),
        (S.SUBMITTED, S.WITHDRAWN),
        (S.UNDER_REVIEW, S.APPROVED),
        (S.UNDER_REVIEW, S.REJECTED),
        (S.APPROVED, S.SETTLED),
    ],
)
def test_allowed(current, target):
    assert_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (S.SUBMITTED, S.APPROVED),  # must be reviewed first
        (S.SUBMITTED, S.SETTLED),
        (S.UNDER_REVIEW, S.WITHDRAWN),
        (S.REJECTED, S.APPROVED),
        (S.SETTLED, S.REJECTED),
        (S.WITHDRAWN, S.UNDER_REVIEW),
    ],
)
def test_forbidden(current, target):
    with pytest.raises(ClaimRuleError, match="invalid_status_transition"):
        assert_transition(current, target)


def test_decision_rules():
    validate_decision(S.APPROVED, 1000, 800, None)
    validate_decision(S.UNDER_REVIEW, 1000, None, None)
    with pytest.raises(ClaimRuleError, match="approved_amount_required"):
        validate_decision(S.APPROVED, 1000, None, None)
    with pytest.raises(ClaimRuleError, match="exceeds_claim"):
        validate_decision(S.APPROVED, 1000, 1001, None)
    with pytest.raises(ClaimRuleError, match="rejection_reason_required"):
        validate_decision(S.REJECTED, 1000, None, "   ")


def test_claim_type_per_category():
    validate_claim_type("motor", "theft")
    with pytest.raises(ClaimRuleError):
        validate_claim_type("motor", "hospitalisation")
    with pytest.raises(ClaimRuleError):
        validate_claim_type("pets", "theft")


def test_incident_date_rules():
    now = utcnow()
    start, end = now - timedelta(days=10), now + timedelta(days=355)
    today = now.date()
    validate_incident_date(today, start, end, today)
    with pytest.raises(ClaimRuleError, match="incident_in_future"):
        validate_incident_date(today + timedelta(days=1), start, end, today)
    with pytest.raises(ClaimRuleError, match="outside_coverage"):
        validate_incident_date(today - timedelta(days=11), start, end, today)


def test_cover_accounting():
    claims = [
        ("SUBMITTED", 100.0, None),
        ("UNDER_REVIEW", 50.0, None),
        ("APPROVED", 400.0, 300.0),
        ("SETTLED", 200.0, 150.0),
        ("REJECTED", 999.0, None),
        ("WITHDRAWN", 999.0, None),
    ]
    assert committed_amount(claims) == 600.0
    assert remaining_cover(1000, claims) == 400.0
    assert remaining_cover(100, claims) == 0.0


def test_claim_number():
    number = new_claim_number(utcnow())
    assert number.startswith(f"CLM-{date.today().year}-")
    assert len({new_claim_number(utcnow()) for _ in range(100)}) == 100
