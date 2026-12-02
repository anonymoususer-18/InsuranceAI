from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import PolicyClient, PolicyNotFoundError, get_policy_client
from app.db import get_db
from app.models import Claim
from app.schemas import ClaimCreate, ClaimOut, ClaimTransition, ClaimTypesOut
from app.workflow import (
    CLAIM_TYPES,
    ClaimRuleError,
    ClaimStatus,
    assert_transition,
    new_claim_number,
    remaining_cover,
    validate_claim_type,
    validate_decision,
    validate_incident_date,
)
from insurehub_common.auth import CurrentUser, get_current_user, require_admin
from insurehub_common.utils import utcnow

router = APIRouter(prefix="/api/claims", tags=["claims"])

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(get_current_user)]
AdminDep = Annotated[CurrentUser, Depends(require_admin)]


def _rule_error(exc: ClaimRuleError) -> HTTPException:
    code = (
        status.HTTP_409_CONFLICT
        if exc.code in {"invalid_status_transition", "exceeds_remaining_cover", "duplicate_claim"}
        else status.HTTP_422_UNPROCESSABLE_CONTENT
    )
    return HTTPException(code, exc.code)


def _record(claim: Claim, new_status: ClaimStatus, by: CurrentUser, note: str | None) -> None:
    claim.status = new_status
    claim.history = [
        *claim.history,
        {"status": new_status, "at": utcnow().isoformat(), "by": by.role, "note": note},
    ]


def _load_owned(db: Session, claim_id: str, user: CurrentUser) -> Claim:
    claim = db.get(Claim, claim_id)
    if claim is None or (claim.owner_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "claim_not_found")
    return claim


@router.get("/types", response_model=list[ClaimTypesOut])
def claim_types() -> list[ClaimTypesOut]:
    return [ClaimTypesOut(category=c, claim_types=sorted(t)) for c, t in CLAIM_TYPES.items()]


@router.post("", response_model=ClaimOut, status_code=status.HTTP_201_CREATED)
def file_claim(
    body: ClaimCreate,
    db: DbDep,
    user: UserDep,
    policies: Annotated[PolicyClient, Depends(get_policy_client)],
) -> Claim:
    try:
        policy = policies.get_policy(body.policy_id, user.token)
    except PolicyNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "policy_not_found") from exc
    if policy["owner_id"] != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "policy_not_found")
    if policy["status"] != "ACTIVE":
        raise HTTPException(status.HTTP_409_CONFLICT, "policy_not_active")

    existing = db.execute(
        select(Claim.status, Claim.amount_claimed, Claim.approved_amount).where(
            Claim.policy_id == body.policy_id
        )
    ).all()
    try:
        validate_claim_type(policy["category"], body.claim_type)
        validate_incident_date(
            body.incident_date,
            _parse(policy["start_date"]),
            _parse(policy["end_date"]),
            date.today(),
        )
        live = [e for e in existing if e[0] not in {ClaimStatus.REJECTED, ClaimStatus.WITHDRAWN}]
        if policy["category"] == "life" and live:
            raise ClaimRuleError("duplicate_claim")
        if body.amount > remaining_cover(policy["cover_amount"], [tuple(e) for e in existing]):
            raise ClaimRuleError("exceeds_remaining_cover")
    except ClaimRuleError as exc:
        raise _rule_error(exc) from exc

    claim = Claim(
        claim_number=new_claim_number(utcnow()),
        owner_id=user.id,
        policy_id=policy["id"],
        policy_number=policy["policy_number"],
        category=policy["category"],
        claim_type=body.claim_type,
        incident_date=body.incident_date,
        description=body.description.strip(),
        amount_claimed=body.amount,
        history=[],
    )
    _record(claim, ClaimStatus.SUBMITTED, user, None)
    db.add(claim)
    db.commit()
    return claim


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@router.get("", response_model=list[ClaimOut])
def list_claims(
    db: DbDep,
    user: UserDep,
    all_users: bool = False,
    status_filter: Annotated[ClaimStatus | None, Query(alias="status")] = None,
) -> list[Claim]:
    stmt = select(Claim).order_by(Claim.created_at.desc())
    if not (all_users and user.is_admin):
        stmt = stmt.where(Claim.owner_id == user.id)
    if status_filter:
        stmt = stmt.where(Claim.status == status_filter)
    return list(db.scalars(stmt))


@router.get("/{claim_id}", response_model=ClaimOut)
def get_claim(claim_id: str, db: DbDep, user: UserDep) -> Claim:
    return _load_owned(db, claim_id, user)


@router.post("/{claim_id}/withdraw", response_model=ClaimOut)
def withdraw_claim(claim_id: str, db: DbDep, user: UserDep) -> Claim:
    claim = _load_owned(db, claim_id, user)
    if claim.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "claim_not_found")
    try:
        assert_transition(claim.status, ClaimStatus.WITHDRAWN)
    except ClaimRuleError as exc:
        raise _rule_error(exc) from exc
    _record(claim, ClaimStatus.WITHDRAWN, user, "withdrawn by customer")
    db.commit()
    return claim


@router.post("/{claim_id}/transition", response_model=ClaimOut)
def transition_claim(claim_id: str, body: ClaimTransition, db: DbDep, admin: AdminDep) -> Claim:
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "claim_not_found")
    target = ClaimStatus(body.status)
    try:
        assert_transition(claim.status, target)
        validate_decision(target, claim.amount_claimed, body.approved_amount, body.note)
    except ClaimRuleError as exc:
        raise _rule_error(exc) from exc
    if target == ClaimStatus.APPROVED:
        claim.approved_amount = body.approved_amount
    if body.note:
        claim.decision_note = body.note.strip()
    _record(claim, target, admin, body.note)
    db.commit()
    return claim
