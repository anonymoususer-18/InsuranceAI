"""Mock payment processor. Deterministic so tests and demos are predictable.

Rules:
- We only ever receive an opaque instrument token (e.g. "tok_visa_success", "asha@okbank").
- Anything that looks like a raw card number (13-19 consecutive digits) is refused outright.
- Tokens containing "fail" or "decline" are declined by the "issuer".
"""

import re
import secrets
from dataclasses import dataclass

_PAN_LIKE = re.compile(r"\d[\d -]{11,22}\d")
_UPI = re.compile(r"^[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z]{2,32}$")
_TOKEN = re.compile(r"^tok_[a-zA-Z0-9_]{3,60}$")
_BANK = re.compile(r"^bank_[a-z]{2,20}$")


class RawCardDataError(ValueError):
    pass


class InvalidInstrumentError(ValueError):
    pass


@dataclass(frozen=True)
class ChargeResult:
    success: bool
    provider_ref: str | None
    failure_reason: str | None


def looks_like_pan(value: str) -> bool:
    for match in _PAN_LIKE.finditer(value):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19:
            return True
    return False


def validate_instrument(method: str, token: str) -> None:
    if looks_like_pan(token):
        raise RawCardDataError("raw card numbers are never accepted; tokenise on the client")
    pattern = {"card": _TOKEN, "upi": _UPI, "netbanking": _BANK}[method]
    if not pattern.match(token):
        raise InvalidInstrumentError(f"invalid {method} instrument")


def charge(method: str, token: str, amount: float) -> ChargeResult:
    validate_instrument(method, token)
    if amount <= 0:
        return ChargeResult(False, None, "invalid_amount")
    lowered = token.lower()
    if "fail" in lowered or "decline" in lowered:
        return ChargeResult(False, None, "declined_by_issuer")
    return ChargeResult(True, f"TXN{secrets.token_hex(6).upper()}", None)


def mask_instrument(method: str, token: str) -> str:
    if method == "upi":
        handle, _, bank = token.partition("@")
        return f"{handle[:2]}***@{bank}"
    return f"{token[:8]}…"
