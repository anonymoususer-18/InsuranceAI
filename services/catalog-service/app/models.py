from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from insurehub_common.db import UTCDateTime
from insurehub_common.utils import new_id, utcnow

CATEGORIES: dict[str, dict[str, str]] = {
    "health": {
        "title": "Health Insurance",
        "tagline": "Cashless hospitalisation for you and your family",
        "base_rate_unit": "INR per 1 lakh cover per year at age 30",
    },
    "life": {
        "title": "Term Life Insurance",
        "tagline": "Large life cover at a small yearly premium",
        "base_rate_unit": "INR per 1 lakh cover per year at age 30, non-smoker",
    },
    "motor": {
        "title": "Car Insurance",
        "tagline": "Own-damage + third-party cover with add-ons",
        "base_rate_unit": "Own-damage premium as % of IDV",
    },
    "travel": {
        "title": "Travel Insurance",
        "tagline": "Medical and trip cover for international travel",
        "base_rate_unit": "INR per traveller per day (Asia)",
    },
}


class Insurer(Base):
    __tablename__ = "insurers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    claim_settlement_ratio: Mapped[float] = mapped_column(Float)
    rating: Mapped[float] = mapped_column(Float)
    brand_color: Mapped[str] = mapped_column(String(7))
    plans: Mapped[list["Plan"]] = relationship(back_populates="insurer")


class Plan(Base):
    __tablename__ = "plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    insurer_id: Mapped[str] = mapped_column(ForeignKey("insurers.id"), index=True)
    category: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(120))
    base_rate: Mapped[float] = mapped_column(Float)
    min_cover: Mapped[int] = mapped_column(Integer)
    max_cover: Mapped[int] = mapped_column(Integer)
    min_entry_age: Mapped[int] = mapped_column(Integer, default=18)
    max_entry_age: Mapped[int] = mapped_column(Integer, default=65)
    waiting_period_months: Mapped[int] = mapped_column(Integer, default=0)
    network_hospitals: Mapped[int | None] = mapped_column(Integer, nullable=True)
    features: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    insurer: Mapped[Insurer] = relationship(back_populates="plans", lazy="joined")
