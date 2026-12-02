import pytest

from app.gateway import (
    InvalidInstrumentError,
    RawCardDataError,
    charge,
    looks_like_pan,
    mask_instrument,
)


@pytest.mark.parametrize(
    "value",
    ["4111111111111111", "4111 1111 1111 1111", "tok_4111-1111-1111-1111", "5500000000000004"],
)
def test_pan_detection(value):
    assert looks_like_pan(value)


@pytest.mark.parametrize("value", ["tok_visa_success", "asha@okbank", "9876543210", "bank_hdfc"])
def test_non_pan_values(value):
    assert not looks_like_pan(value)


def test_raw_card_refused_for_every_method():
    for method in ("card", "upi", "netbanking"):
        with pytest.raises(RawCardDataError):
            charge(method, "4111111111111111", 100)


@pytest.mark.parametrize(
    ("method", "token"),
    [("card", "visa"), ("upi", "no-at-sign"), ("netbanking", "hdfc"), ("card", "tok_<script>")],
)
def test_invalid_instruments(method, token):
    with pytest.raises(InvalidInstrumentError):
        charge(method, token, 100)


def test_success_and_decline():
    ok = charge("upi", "asha@okbank", 100)
    assert ok.success
    assert ok.provider_ref.startswith("TXN")
    declined = charge("card", "tok_visa_fail", 100)
    assert not declined.success
    assert declined.failure_reason == "declined_by_issuer"


def test_masking_hides_instrument():
    assert mask_instrument("upi", "asha.rao@okbank") == "as***@okbank"
    assert "success" not in mask_instrument("card", "tok_visa_success")
