from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Age = Annotated[int, Field(ge=0, le=99)]


class HealthDetails(BaseModel):
    member_ages: list[Age] = Field(min_length=1, max_length=6)
    sum_insured: int = Field(ge=100_000, le=50_000_000)
    city_tier: Literal[1, 2, 3] = 2
    smoker: bool = False
    pre_existing_conditions: bool = False


class LifeDetails(BaseModel):
    age: int = Field(ge=18, le=70)
    cover_amount: int = Field(ge=500_000, le=200_000_000)
    term_years: int = Field(ge=5, le=40)
    annual_income: int = Field(ge=100_000, le=1_000_000_000)
    smoker: bool = False


class MotorDetails(BaseModel):
    vehicle_value: int = Field(ge=50_000, le=10_000_000, description="Insured declared value")
    vehicle_age_years: int = Field(ge=0, le=15)
    engine_cc: int = Field(ge=600, le=6000)
    ncb_percent: Literal[0, 20, 25, 35, 45, 50] = 0
    zero_depreciation: bool = False
    city_tier: Literal[1, 2, 3] = 2
    registration_number: str = Field(pattern=r"^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}$")


class TravelDetails(BaseModel):
    destination: Literal["asia", "europe", "usa_canada", "worldwide"]
    trip_days: int = Field(ge=1, le=180)
    traveller_ages: list[Age] = Field(min_length=1, max_length=6)
    sum_insured: int = Field(ge=500_000, le=50_000_000)


class HealthQuoteRequest(BaseModel):
    category: Literal["health"]
    details: HealthDetails


class LifeQuoteRequest(BaseModel):
    category: Literal["life"]
    details: LifeDetails

    @model_validator(mode="after")
    def term_within_age_limit(self) -> "LifeQuoteRequest":
        if self.details.age + self.details.term_years > 85:
            raise ValueError("age + term_years must not exceed 85")
        return self


class MotorQuoteRequest(BaseModel):
    category: Literal["motor"]
    details: MotorDetails


class TravelQuoteRequest(BaseModel):
    category: Literal["travel"]
    details: TravelDetails


QuoteRequest = Annotated[
    HealthQuoteRequest | LifeQuoteRequest | MotorQuoteRequest | TravelQuoteRequest,
    Field(discriminator="category"),
]


class InsurerSummary(BaseModel):
    id: str
    name: str
    rating: float
    claim_settlement_ratio: float
    brand_color: str


class OfferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    plan_id: str
    plan_name: str
    insurer: InsurerSummary
    cover_amount: int
    base_premium: float
    gst: float
    total_premium: float
    coverage_days: int
    breakdown: list[dict[str, Any]]
    features: list[str]
    network_hospitals: int | None


class IneligibleOut(BaseModel):
    plan_id: str
    plan_name: str
    insurer_name: str
    reason: str


class QuoteOut(BaseModel):
    id: str
    category: str
    details: dict[str, Any]
    created_at: datetime
    expires_at: datetime
    expired: bool
    offers: list[OfferOut]
    ineligible: list[IneligibleOut]


class QuoteSummary(BaseModel):
    id: str
    category: str
    created_at: datetime
    expired: bool
    best_premium: float | None
    offer_count: int
