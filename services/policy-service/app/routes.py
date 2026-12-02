from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import QuoteClient, QuoteNotFoundError, get_quote_client
from app.db import get_db
from app.lifecycle import (
    InvalidTransitionError,
    PolicyStatus,
    assert_transition,
    coverage_window,
    effective_status,
    new_policy_number,
    within_free_look,
)
from app.models import Policy
from app.schemas import ActivateRequest, PolicyCreate, PolicyOut
from insurehub_common.auth import CurrentUser, get_current_user, require_internal_token
from insurehub_common.utils import utcnow

router = APIRouter(prefix="/api/policies", tags=["policies"])
internal_router = APIRouter(
    prefix="/internal/policies",
    tags=["internal"],
    dependencies=[Depends(require_internal_token)],
)

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(get_current_user)]


def to_out(policy: Policy) -> PolicyOut:
    now = utcnow()
    out = PolicyOut.model_validate(policy)
    out.status = effective_status(policy.status, policy.end_date, now)
    out.within_free_look = out.status == PolicyStatus.ACTIVE and within_free_look(
        policy.activated_at, now
    )
    return out


def _load_owned(db: Session, policy_id: str, user: CurrentUser) -> Policy:
    policy = db.get(Policy, policy_id)
    if policy is None or (policy.owner_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "policy_not_found")
    return policy


@router.post("", response_model=PolicyOut, status_code=status.HTTP_201_CREATED)
def create_policy(
    body: PolicyCreate,
    db: DbDep,
    user: UserDep,
    quotes: Annotated[QuoteClient, Depends(get_quote_client)],
    response: Response,
) -> PolicyOut:
    # Idempotency: re-submitting the same offer returns the existing pending policy.
    existing = db.scalar(
        select(Policy).where(
            Policy.owner_id == user.id,
            Policy.offer_id == body.offer_id,
            Policy.status == PolicyStatus.PENDING_PAYMENT,
        )
    )
    if existing:
        response.status_code = status.HTTP_200_OK
        return to_out(existing)

    try:
        quote = quotes.get_quote(body.quote_id, user.token)
    except QuoteNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "quote_not_found") from exc
    if quote["expired"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "quote_expired")
    offer = next((o for o in quote["offers"] if o["id"] == body.offer_id), None)
    if offer is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "offer_not_in_quote")
    if quote["category"] == "life" and not (
        body.insured.nominee_name and body.insured.nominee_relation
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "nominee_required_for_life")

    now = utcnow()
    policy = Policy(
        policy_number=new_policy_number(quote["category"], now),
        owner_id=user.id,
        status=PolicyStatus.PENDING_PAYMENT,
        quote_id=quote["id"],
        offer_id=offer["id"],
        plan_id=offer["plan_id"],
        plan_name=offer["plan_name"],
        insurer_name=offer["insurer"]["name"],
        category=quote["category"],
        cover_amount=offer["cover_amount"],
        base_premium=offer["base_premium"],
        gst=offer["gst"],
        premium=offer["total_premium"],
        coverage_days=offer["coverage_days"],
        insured_name=body.insured.full_name,
        insured_dob=body.insured.date_of_birth,
        insured_email=str(body.insured.email),
        insured_phone=body.insured.phone,
        nominee_name=body.insured.nominee_name,
        nominee_relation=body.insured.nominee_relation,
        created_at=now,
    )
    db.add(policy)
    db.commit()
    return to_out(policy)


@router.get("", response_model=list[PolicyOut])
def list_policies(db: DbDep, user: UserDep, all_users: bool = False) -> list[PolicyOut]:
    stmt = select(Policy).order_by(Policy.created_at.desc())
    if not (all_users and user.is_admin):
        stmt = stmt.where(Policy.owner_id == user.id)
    return [to_out(p) for p in db.scalars(stmt)]


@router.get("/{policy_id}", response_model=PolicyOut)
def get_policy(policy_id: str, db: DbDep, user: UserDep) -> PolicyOut:
    return to_out(_load_owned(db, policy_id, user))


@router.post("/{policy_id}/cancel", response_model=PolicyOut)
def cancel_policy(policy_id: str, db: DbDep, user: UserDep) -> PolicyOut:
    policy = _load_owned(db, policy_id, user)
    now = utcnow()
    current = effective_status(policy.status, policy.end_date, now)
    try:
        assert_transition(current, PolicyStatus.CANCELLED)
    except InvalidTransitionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "invalid_status_transition") from exc
    if current == PolicyStatus.ACTIVE and not within_free_look(policy.activated_at, now):
        raise HTTPException(status.HTTP_409_CONFLICT, "free_look_period_over")
    policy.status = PolicyStatus.CANCELLED
    policy.cancelled_at = now
    db.commit()
    return to_out(policy)


@internal_router.post("/{policy_id}/activate", response_model=PolicyOut)
def activate_policy(policy_id: str, body: ActivateRequest, db: DbDep) -> PolicyOut:
    policy = db.get(Policy, policy_id)
    if policy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "policy_not_found")
    if policy.status == PolicyStatus.ACTIVE and policy.payment_id == body.payment_id:
        return to_out(policy)  # idempotent retry from payment-service
    try:
        assert_transition(policy.status, PolicyStatus.ACTIVE)
    except InvalidTransitionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "invalid_status_transition") from exc
    now = utcnow()
    policy.start_date, policy.end_date = coverage_window(now, policy.coverage_days)
    policy.status = PolicyStatus.ACTIVE
    policy.activated_at = now
    policy.payment_id = body.payment_id
    db.commit()
    return to_out(policy)
