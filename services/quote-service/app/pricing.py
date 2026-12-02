"""Pure premium-rating engine. No I/O, no framework imports — unit-test everything here.

Each `price_<category>` takes the plan (as served by catalog-service) and validated customer details
and returns a `PriceResult`, or raises `Ineligible` with a human-readable reason.
All money math uses Decimal and is rounded half-up to 2 dp at the end.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

GST_RATE = Decimal("0.18")
LAKH = Decimal(100_000)
TWO_DP = Decimal("0.01")

CITY_TIER_HEALTH = {1: Decimal("1.15"), 2: Decimal("1.00"), 3: Decimal("0.90")}
CITY_TIER_MOTOR = {1: Decimal("1.10"), 2: Decimal("1.00"), 3: Decimal("0.95")}
DESTINATION_FACTOR = {
    "asia": Decimal("1.0"),
    "europe": Decimal("1.6"),
    "usa_canada": Decimal("2.4"),
    "worldwide": Decimal("2.6"),
}
VALID_NCB = {0, 20, 25, 35, 45, 50}
MOTOR_THIRD_PARTY = [(1000, Decimal(2094)), (1500, Decimal(3416)), (10_000, Decimal(7897))]


class Ineligible(Exception):  # noqa: N818 - domain term, not an error in the HTTP sense
    """Plan cannot be offered for these details."""


@dataclass
class PriceResult:
    cover_amount: int
    base_premium: Decimal
    coverage_days: int
    breakdown: list[dict[str, Any]] = field(default_factory=list)

    @property
    def gst(self) -> Decimal:
        return money(self.base_premium * GST_RATE)

    @property
    def total(self) -> Decimal:
        return money(self.base_premium + self.gst)


def money(value: Decimal) -> Decimal:
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _check_cover(plan: dict[str, Any], cover: int) -> None:
    if not plan["min_cover"] <= cover <= plan["max_cover"]:
        raise Ineligible(
            f"cover must be between {plan['min_cover']:,} and {plan['max_cover']:,} for this plan"
        )


def _check_max_age(plan: dict[str, Any], ages: list[int]) -> None:
    if max(ages) > plan["max_entry_age"]:
        raise Ineligible(f"maximum entry age is {plan['max_entry_age']}")


# ---------------------------------------------------------------- health


def health_age_factor(age: int) -> Decimal:
    bands = [(17, "0.60"), (25, "0.85"), (35, "1.00"), (45, "1.35"), (55, "2.00"), (65, "3.00")]
    for upper, factor in bands:
        if age <= upper:
            return Decimal(factor)
    return Decimal("4.20")


def health_cover_units(sum_insured: int) -> Decimal:
    """Lakhs of cover, with the slice above 10 lakh charged at 40% (claims rarely reach it)."""
    lakhs = Decimal(sum_insured) / LAKH
    if lakhs <= 10:
        return lakhs
    return Decimal(10) + (lakhs - 10) * Decimal("0.40")


def price_health(plan: dict[str, Any], d: dict[str, Any]) -> PriceResult:
    ages: list[int] = d["member_ages"]
    cover = d["sum_insured"]
    _check_cover(plan, cover)
    _check_max_age(plan, ages)
    eldest = max(ages)
    if min(ages) < 18 and len(ages) == 1:
        raise Ineligible("a child cannot be the only insured member")
    if eldest < plan["min_entry_age"]:
        raise Ineligible(f"eldest member must be at least {plan['min_entry_age']}")

    base = Decimal(str(plan["base_rate"])) * health_cover_units(cover)
    age_f = health_age_factor(eldest)
    floater_f = Decimal(1) + Decimal("0.45") * (len(ages) - 1)
    city_f = CITY_TIER_HEALTH[d["city_tier"]]
    smoker_f = Decimal("1.25") if d["smoker"] else Decimal(1)
    ped_f = Decimal("1.20") if d["pre_existing_conditions"] else Decimal(1)
    premium = money(base * age_f * floater_f * city_f * smoker_f * ped_f)
    return PriceResult(
        cover_amount=cover,
        base_premium=premium,
        coverage_days=365,
        breakdown=[
            {"label": "Base rate for cover", "value": str(money(base))},
            {"label": f"Age factor (eldest {eldest})", "value": f"x{age_f}"},
            {"label": f"Family floater ({len(ages)} members)", "value": f"x{floater_f}"},
            {"label": f"City tier {d['city_tier']}", "value": f"x{city_f}"},
            {"label": "Smoker loading", "value": f"x{smoker_f}"},
            {"label": "Pre-existing conditions", "value": f"x{ped_f}"},
        ],
    )


# ---------------------------------------------------------------- life (term)


def life_age_factor(age: int) -> Decimal:
    return Decimal("1.065") ** (age - 30)


def price_life(plan: dict[str, Any], d: dict[str, Any]) -> PriceResult:
    age, cover, term = d["age"], d["cover_amount"], d["term_years"]
    _check_cover(plan, cover)
    if not plan["min_entry_age"] <= age <= plan["max_entry_age"]:
        raise Ineligible(
            f"entry age must be between {plan['min_entry_age']} and {plan['max_entry_age']}"
        )
    if age + term > 85:
        raise Ineligible("cover cannot extend beyond age 85")
    if cover > d["annual_income"] * 25:
        raise Ineligible("cover cannot exceed 25x annual income")

    base = Decimal(str(plan["base_rate"])) * Decimal(cover) / LAKH
    age_f = life_age_factor(age)
    smoker_f = Decimal("1.80") if d["smoker"] else Decimal(1)
    term_f = max(Decimal("0.70"), Decimal(1) + Decimal("0.012") * (term - 20))
    size_f = Decimal("0.90") if cover >= 100 * LAKH else Decimal(1)
    premium = money(base * age_f * smoker_f * term_f * size_f)
    return PriceResult(
        cover_amount=cover,
        base_premium=premium,
        coverage_days=365,
        breakdown=[
            {"label": "Base rate for cover", "value": str(money(base))},
            {"label": f"Age {age}", "value": f"x{money(age_f)}"},
            {"label": "Tobacco user", "value": f"x{smoker_f}"},
            {"label": f"Policy term {term} years", "value": f"x{money(term_f)}"},
            {"label": "High cover discount", "value": f"x{size_f}"},
            {"label": "Premium frequency", "value": "yearly"},
        ],
    )


# ---------------------------------------------------------------- motor


def motor_age_factor(vehicle_age: int) -> Decimal:
    if vehicle_age <= 1:
        return Decimal("1.00")
    if vehicle_age <= 4:
        return Decimal("1.05")
    if vehicle_age <= 9:
        return Decimal("1.10")
    return Decimal("1.20")


def motor_third_party(engine_cc: int) -> Decimal:
    for upper, premium in MOTOR_THIRD_PARTY:
        if engine_cc <= upper:
            return premium
    raise Ineligible("engine capacity not supported")


def price_motor(plan: dict[str, Any], d: dict[str, Any]) -> PriceResult:
    idv = d["vehicle_value"]
    _check_cover(plan, idv)
    if d["ncb_percent"] not in VALID_NCB:
        raise Ineligible("invalid no-claim bonus slab")
    if d["zero_depreciation"] and d["vehicle_age_years"] > 5:
        raise Ineligible("zero depreciation is only available for cars up to 5 years old")

    od = Decimal(idv) * Decimal(str(plan["base_rate"])) / Decimal(100)
    od = od * motor_age_factor(d["vehicle_age_years"]) * CITY_TIER_MOTOR[d["city_tier"]]
    ncb = od * Decimal(d["ncb_percent"]) / Decimal(100)
    od_net = od - ncb
    zero_dep = od_net * Decimal("0.15") if d["zero_depreciation"] else Decimal(0)
    tp = motor_third_party(d["engine_cc"])
    premium = money(od_net + zero_dep + tp)
    return PriceResult(
        cover_amount=idv,
        base_premium=premium,
        coverage_days=365,
        breakdown=[
            {"label": "Own damage", "value": str(money(od))},
            {"label": f"No-claim bonus {d['ncb_percent']}%", "value": f"-{money(ncb)}"},
            {"label": "Zero depreciation add-on", "value": str(money(zero_dep))},
            {"label": f"Third-party ({d['engine_cc']} cc)", "value": str(tp)},
        ],
    )


# ---------------------------------------------------------------- travel


def travel_age_factor(age: int) -> Decimal:
    if age <= 40:
        return Decimal("1.0")
    if age <= 60:
        return Decimal("1.5")
    if age <= 70:
        return Decimal("2.2")
    return Decimal("3.0")


def price_travel(plan: dict[str, Any], d: dict[str, Any]) -> PriceResult:
    ages: list[int] = d["traveller_ages"]
    cover, days = d["sum_insured"], d["trip_days"]
    _check_cover(plan, cover)
    _check_max_age(plan, ages)
    if min(ages) < plan["min_entry_age"]:
        raise Ineligible(f"minimum traveller age is {plan['min_entry_age']}")

    per_day = Decimal(str(plan["base_rate"]))
    age_sum = sum((travel_age_factor(a) for a in ages), Decimal(0))
    dest_f = DESTINATION_FACTOR[d["destination"]]
    cover_f = Decimal(1) + (Decimal(cover) / (25 * LAKH) - 1) * Decimal("0.10")
    premium = money(per_day * days * age_sum * dest_f * cover_f)
    return PriceResult(
        cover_amount=cover,
        base_premium=premium,
        coverage_days=days,
        breakdown=[
            {"label": f"{days} days at {per_day}/day", "value": str(money(per_day * days))},
            {"label": f"{len(ages)} traveller(s), age-weighted", "value": f"x{age_sum}"},
            {"label": f"Destination: {d['destination']}", "value": f"x{dest_f}"},
            {"label": "Sum insured factor", "value": f"x{money(cover_f)}"},
        ],
    )


PRICERS = {
    "health": price_health,
    "life": price_life,
    "motor": price_motor,
    "travel": price_travel,
}


def price(category: str, plan: dict[str, Any], details: dict[str, Any]) -> PriceResult:
    return PRICERS[category](plan, details)
