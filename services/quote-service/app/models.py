from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from insurehub_common.db import UTCDateTime
from insurehub_common.utils import as_utc, new_id, utcnow


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    category: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
    ineligible: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)

    offers: Mapped[list["QuoteOffer"]] = relationship(
        back_populates="quote",
        order_by="QuoteOffer.total_premium",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    @property
    def expired(self) -> bool:
        return as_utc(self.expires_at) <= utcnow()


class QuoteOffer(Base):
    """Immutable snapshot of a priced plan, so later services never re-price or re-read catalog."""

    __tablename__ = "quote_offers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    quote_id: Mapped[str] = mapped_column(ForeignKey("quotes.id"), index=True)
    plan_id: Mapped[str] = mapped_column(String(36))
    plan_name: Mapped[str] = mapped_column(String(120))
    insurer: Mapped[dict[str, Any]] = mapped_column(JSON)
    cover_amount: Mapped[int] = mapped_column(Integer)
    base_premium: Mapped[float] = mapped_column(Float)
    gst: Mapped[float] = mapped_column(Float)
    total_premium: Mapped[float] = mapped_column(Float)
    coverage_days: Mapped[int] = mapped_column(Integer)
    breakdown: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    features: Mapped[list[str]] = mapped_column(JSON)
    network_hospitals: Mapped[int | None] = mapped_column(Integer, nullable=True)

    quote: Mapped[Quote] = relationship(back_populates="offers")
