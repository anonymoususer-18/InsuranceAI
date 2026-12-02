from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Category = Literal["health", "life", "motor", "travel"]


class CategoryOut(BaseModel):
    key: Category
    title: str
    tagline: str
    base_rate_unit: str
    plan_count: int


class InsurerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    claim_settlement_ratio: float
    rating: float
    brand_color: str


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    category: Category
    name: str
    base_rate: float
    min_cover: int
    max_cover: int
    min_entry_age: int
    max_entry_age: int
    waiting_period_months: int
    network_hospitals: int | None
    features: list[str]
    is_active: bool
    insurer: InsurerOut


class PlanCreate(BaseModel):
    insurer_id: str
    category: Category
    name: str = Field(min_length=3, max_length=120)
    base_rate: float = Field(gt=0, le=100_000)
    min_cover: int = Field(gt=0)
    max_cover: int = Field(gt=0)
    min_entry_age: int = Field(default=18, ge=0, le=100)
    max_entry_age: int = Field(default=65, ge=0, le=100)
    waiting_period_months: int = Field(default=0, ge=0, le=60)
    network_hospitals: int | None = Field(default=None, ge=0)
    features: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def ranges_are_ordered(self) -> "PlanCreate":
        if self.min_cover > self.max_cover:
            raise ValueError("min_cover must be <= max_cover")
        if self.min_entry_age > self.max_entry_age:
            raise ValueError("min_entry_age must be <= max_entry_age")
        return self


class PlanUpdate(BaseModel):
    base_rate: float | None = Field(default=None, gt=0, le=100_000)
    is_active: bool | None = None
    features: list[str] | None = Field(default=None, max_length=20)
