from datetime import date, datetime

from sqlalchemy import Date, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.lifecycle import PolicyStatus
from insurehub_common.db import UTCDateTime
from insurehub_common.utils import new_id, utcnow


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    policy_number: Mapped[str] = mapped_column(String(32), unique=True)
    owner_id: Mapped[str] = mapped_column(String(36), index=True)
    status: Mapped[str] = mapped_column(String(20), default=PolicyStatus.PENDING_PAYMENT)

    # Snapshot of the quote offer at purchase time (never re-priced).
    quote_id: Mapped[str] = mapped_column(String(36))
    offer_id: Mapped[str] = mapped_column(String(36), index=True)
    plan_id: Mapped[str] = mapped_column(String(36))
    plan_name: Mapped[str] = mapped_column(String(120))
    insurer_name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(20))
    cover_amount: Mapped[int] = mapped_column(Integer)
    base_premium: Mapped[float] = mapped_column(Float)
    gst: Mapped[float] = mapped_column(Float)
    premium: Mapped[float] = mapped_column(Float)
    coverage_days: Mapped[int] = mapped_column(Integer)

    # Insured person
    insured_name: Mapped[str] = mapped_column(String(120))
    insured_dob: Mapped[date] = mapped_column(Date)
    insured_email: Mapped[str] = mapped_column(String(254))
    insured_phone: Mapped[str] = mapped_column(String(15))
    nominee_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    nominee_relation: Mapped[str | None] = mapped_column(String(30), nullable=True)

    payment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    start_date: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    end_date: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
