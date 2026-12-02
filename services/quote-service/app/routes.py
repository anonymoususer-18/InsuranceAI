from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import CatalogClient, get_catalog_client
from app.config import Settings, get_settings
from app.db import get_db
from app.models import Quote, QuoteOffer
from app.pricing import Ineligible, price
from app.schemas import QuoteOut, QuoteRequest, QuoteSummary
from insurehub_common.auth import CurrentUser, get_current_user, get_optional_user
from insurehub_common.utils import utcnow

router = APIRouter(prefix="/api/quotes", tags=["quotes"])

DbDep = Annotated[Session, Depends(get_db)]


def _to_out(quote: Quote) -> QuoteOut:
    return QuoteOut.model_validate(
        {
            "id": quote.id,
            "category": quote.category,
            "details": quote.details,
            "created_at": quote.created_at,
            "expires_at": quote.expires_at,
            "expired": quote.expired,
            "offers": quote.offers,
            "ineligible": quote.ineligible,
        },
        from_attributes=True,
    )


@router.post("", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
def create_quote(
    body: Annotated[QuoteRequest, Body()],
    db: DbDep,
    catalog: Annotated[CatalogClient, Depends(get_catalog_client)],
    settings: Annotated[Settings, Depends(get_settings)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)],
) -> QuoteOut:
    details = body.details.model_dump()
    now = utcnow()
    quote = Quote(
        category=body.category,
        owner_id=user.id if user else None,
        details=details,
        created_at=now,
        expires_at=now + timedelta(days=settings.quote_ttl_days),
        ineligible=[],
    )
    ineligible: list[dict[str, str]] = []
    for plan in catalog.active_plans(body.category):
        try:
            result = price(body.category, plan, details)
        except Ineligible as reason:
            ineligible.append(
                {
                    "plan_id": plan["id"],
                    "plan_name": plan["name"],
                    "insurer_name": plan["insurer"]["name"],
                    "reason": str(reason),
                }
            )
            continue
        quote.offers.append(
            QuoteOffer(
                plan_id=plan["id"],
                plan_name=plan["name"],
                insurer={
                    "id": plan["insurer"]["id"],
                    "name": plan["insurer"]["name"],
                    "rating": plan["insurer"]["rating"],
                    "claim_settlement_ratio": plan["insurer"]["claim_settlement_ratio"],
                    "brand_color": plan["insurer"]["brand_color"],
                },
                cover_amount=result.cover_amount,
                base_premium=float(result.base_premium),
                gst=float(result.gst),
                total_premium=float(result.total),
                coverage_days=result.coverage_days,
                breakdown=result.breakdown,
                features=plan.get("features", []),
                network_hospitals=plan.get("network_hospitals"),
            )
        )
    quote.ineligible = ineligible
    quote.offers.sort(key=lambda o: o.total_premium)
    db.add(quote)
    db.commit()
    return _to_out(quote)


@router.get("", response_model=list[QuoteSummary])
def my_quotes(db: DbDep, user: Annotated[CurrentUser, Depends(get_current_user)]):
    quotes = db.scalars(
        select(Quote).where(Quote.owner_id == user.id).order_by(Quote.created_at.desc()).limit(20)
    )
    return [
        QuoteSummary(
            id=q.id,
            category=q.category,
            created_at=q.created_at,
            expired=q.expired,
            best_premium=q.offers[0].total_premium if q.offers else None,
            offer_count=len(q.offers),
        )
        for q in quotes
    ]


@router.get("/{quote_id}", response_model=QuoteOut)
def get_quote(
    quote_id: str,
    db: DbDep,
    user: Annotated[CurrentUser | None, Depends(get_optional_user)],
) -> QuoteOut:
    quote = db.get(Quote, quote_id)
    # Anonymous quotes are shareable by (unguessable) id; owned quotes are private.
    # 404 rather than 403 so we don't reveal that someone else's quote exists.
    if quote is None or (
        quote.owner_id is not None
        and (user is None or (user.id != quote.owner_id and not user.is_admin))
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "quote_not_found")
    return _to_out(quote)
