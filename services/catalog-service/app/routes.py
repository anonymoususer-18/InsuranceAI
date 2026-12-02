from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import CATEGORIES, Insurer, Plan
from app.schemas import Category, CategoryOut, InsurerOut, PlanCreate, PlanOut, PlanUpdate
from insurehub_common.auth import CurrentUser, require_admin

router = APIRouter(prefix="/api/catalog", tags=["catalog"])

DbDep = Annotated[Session, Depends(get_db)]
AdminDep = Annotated[CurrentUser, Depends(require_admin)]


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: DbDep) -> list[CategoryOut]:
    counts = dict(
        db.execute(
            select(Plan.category, func.count()).where(Plan.is_active).group_by(Plan.category)
        ).all()
    )
    return [
        CategoryOut(key=key, plan_count=counts.get(key, 0), **meta)  # type: ignore[arg-type]
        for key, meta in CATEGORIES.items()
    ]


@router.get("/insurers", response_model=list[InsurerOut])
def list_insurers(db: DbDep) -> list[Insurer]:
    return list(db.scalars(select(Insurer).order_by(Insurer.name)))


@router.get("/plans", response_model=list[PlanOut])
def list_plans(
    db: DbDep,
    category: Category | None = None,
    insurer_id: str | None = None,
    q: Annotated[str | None, Query(max_length=60)] = None,
    include_inactive: bool = False,
) -> list[Plan]:
    stmt = select(Plan).order_by(Plan.category, Plan.name)
    if not include_inactive:
        stmt = stmt.where(Plan.is_active)
    if category:
        stmt = stmt.where(Plan.category == category)
    if insurer_id:
        stmt = stmt.where(Plan.insurer_id == insurer_id)
    if q:
        stmt = stmt.where(Plan.name.ilike(f"%{q}%"))  # bound parameter, not string SQL
    return list(db.scalars(stmt).unique())


@router.get("/plans/{plan_id}", response_model=PlanOut)
def get_plan(plan_id: str, db: DbDep) -> Plan:
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "plan_not_found")
    return plan


@router.post("/plans", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(body: PlanCreate, db: DbDep, _: AdminDep) -> Plan:
    if db.get(Insurer, body.insurer_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_insurer")
    plan = Plan(**body.model_dump())
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


@router.patch("/plans/{plan_id}", response_model=PlanOut)
def update_plan(plan_id: str, body: PlanUpdate, db: DbDep, _: AdminDep) -> Plan:
    plan = db.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "plan_not_found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(plan, field, value)
    db.commit()
    db.refresh(plan)
    return plan
