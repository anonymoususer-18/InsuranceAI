from datetime import timedelta

import pytest

from app.lifecycle import (
    InvalidTransitionError,
    PolicyStatus,
    assert_transition,
    effective_status,
    new_policy_number,
    within_free_look,
)
from insurehub_common.utils import utcnow

S = PolicyStatus


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (S.PENDING_PAYMENT, S.ACTIVE),
        (S.PENDING_PAYMENT, S.CANCELLED),
        (S.ACTIVE, S.CANCELLED),
        (S.ACTIVE, S.EXPIRED),
    ],
)
def test_allowed_transitions(current, target):
    assert_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (S.CANCELLED, S.ACTIVE),
        (S.EXPIRED, S.ACTIVE),
        (S.ACTIVE, S.PENDING_PAYMENT),
        (S.PENDING_PAYMENT, S.EXPIRED),
        (S.CANCELLED, S.CANCELLED),
    ],
)
def test_forbidden_transitions(current, target):
    with pytest.raises(InvalidTransitionError):
        assert_transition(current, target)


def test_active_policy_past_end_reads_expired():
    now = utcnow()
    assert effective_status("ACTIVE", now - timedelta(seconds=1), now) == S.EXPIRED
    assert effective_status("ACTIVE", now + timedelta(days=1), now) == S.ACTIVE
    assert effective_status("CANCELLED", now - timedelta(days=1), now) == S.CANCELLED


def test_free_look_window():
    now = utcnow()
    assert within_free_look(now - timedelta(days=14), now)
    assert not within_free_look(now - timedelta(days=16), now)
    assert not within_free_look(None, now)


def test_policy_number_format_and_uniqueness():
    now = utcnow()
    numbers = {new_policy_number("health", now) for _ in range(200)}
    assert len(numbers) == 200
    sample = next(iter(numbers))
    assert sample.startswith(f"IH-HLT-{now.year}-")
    assert new_policy_number("pets", now).startswith("IH-GEN-")
