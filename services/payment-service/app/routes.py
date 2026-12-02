import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import PolicyClient, PolicyNotFoundError, get_policy_client
from app.db import get_db
from app.gateway import InvalidInstrumentError, RawCardDataError, charge, mask_instrument
from app.models import Payment, PaymentStatus
from app.schemas import PaymentConfirm, PaymentCreate, PaymentOut
from insurehub_common.auth import CurrentUser, get_current_user
from insurehub_common.http import UpstreamError

logger = logging.getLogger("insurehub")
router = APIRouter(prefix="/api/payments", tags=["payments"])

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(get_current_user)]
PolicyDep = Annotated[PolicyClient, Depends(get_policy_client)]


def _payable_policy(policies: PolicyClient, policy_id: str, user: CurrentUser) -> dict:
    try:
        policy = policies.get_policy(policy_id, user.token)
    except PolicyNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "policy_not_found") from exc
    if policy["owner_id"] != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "policy_not_found")
    if policy["status"] != "PENDING_PAYMENT":
        raise HTTPException(status.HTTP_409_CONFLICT, "policy_not_payable")
    return policy


def _load_owned(db: Session, payment_id: str, user: CurrentUser) -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None or (payment.owner_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "payment_not_found")
    return payment


def _try_activate(db: Session, payment: Payment, policies: PolicyClient) -> None:
    try:
        policies.activate(payment.policy_id, payment.id)
        payment.policy_activated = True
    except UpstreamError:
        # Money is captured; activation will be retried via /sync. Never lose the payment.
        logger.warning(
            "policy_activation_deferred", extra={"extra_fields": {"payment_id": payment.id}}
        )
    db.commit()


@router.post("", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def create_payment(
    body: PaymentCreate, db: DbDep, user: UserDep, policies: PolicyDep, response: Response
) -> Payment:
    existing = db.scalar(
        select(Payment).where(
            Payment.policy_id == body.policy_id,
            Payment.owner_id == user.id,
            Payment.status != PaymentStatus.SUCCESS,
        )
    )
    policy = _payable_policy(policies, body.policy_id, user)
    if existing:
        response.status_code = status.HTTP_200_OK
        return existing
    payment = Payment(
        owner_id=user.id,
        policy_id=policy["id"],
        policy_number=policy["policy_number"],
        amount=policy["premium"],  # authoritative amount from policy-service
    )
    db.add(payment)
    db.commit()
    return payment


@router.post("/{payment_id}/confirm", response_model=PaymentOut)
def confirm_payment(
    payment_id: str, body: PaymentConfirm, db: DbDep, user: UserDep, policies: PolicyDep
) -> Payment:
    payment = _load_owned(db, payment_id, user)
    if payment.status == PaymentStatus.SUCCESS:
        return payment  # idempotent: never charge twice

    policy = _payable_policy(policies, payment.policy_id, user)
    if abs(policy["premium"] - payment.amount) > 0.005:
        raise HTTPException(status.HTTP_409_CONFLICT, "amount_mismatch")

    try:
        result = charge(body.method, body.instrument_token, payment.amount)
    except RawCardDataError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "raw_card_data_not_accepted"
        ) from exc
    except InvalidInstrumentError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_instrument") from exc

    payment.attempts += 1
    payment.method = body.method
    payment.instrument_masked = mask_instrument(body.method, body.instrument_token)
    if not result.success:
        payment.status = PaymentStatus.FAILED
        payment.failure_reason = result.failure_reason
        db.commit()
        return payment

    payment.status = PaymentStatus.SUCCESS
    payment.failure_reason = None
    payment.provider_ref = result.provider_ref
    db.commit()
    _try_activate(db, payment, policies)
    return payment


@router.post("/{payment_id}/sync", response_model=PaymentOut)
def sync_activation(payment_id: str, db: DbDep, user: UserDep, policies: PolicyDep) -> Payment:
    """Retry policy activation for a captured payment whose activation call failed."""
    payment = _load_owned(db, payment_id, user)
    if payment.status != PaymentStatus.SUCCESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "payment_not_successful")
    if not payment.policy_activated:
        _try_activate(db, payment, policies)
    return payment


@router.get("", response_model=list[PaymentOut])
def list_payments(db: DbDep, user: UserDep) -> list[Payment]:
    return list(
        db.scalars(
            select(Payment).where(Payment.owner_id == user.id).order_by(Payment.created_at.desc())
        )
    )


@router.get("/{payment_id}", response_model=PaymentOut)
def get_payment(payment_id: str, db: DbDep, user: UserDep) -> Payment:
    return _load_owned(db, payment_id, user)
