from decimal import Decimal

import pytest

from app.pricing import (
    Ineligible,
    health_age_factor,
    health_cover_units,
    money,
    motor_third_party,
    price,
    travel_age_factor,
)
from tests.conftest import make_plan

HEALTH = make_plan("h", "health")
LIFE = make_plan("l", "life")
MOTOR = make_plan("m", "motor")
TRAVEL = make_plan("t", "travel")


def health_details(**kw):
    base = {
        "member_ages": [30],
        "sum_insured": 500_000,
        "city_tier": 2,
        "smoker": False,
        "pre_existing_conditions": False,
    }
    return {**base, **kw}


# ---------------------------------------------------------------- health


@pytest.mark.parametrize(
    ("age", "factor"),
    [
        (5, "0.60"),
        (17, "0.60"),
        (18, "0.85"),
        (30, "1.00"),
        (45, "1.35"),
        (60, "3.00"),
        (70, "4.20"),
    ],
)
def test_health_age_bands(age, factor):
    assert health_age_factor(age) == Decimal(factor)


def test_health_cover_units_taper_above_ten_lakh():
    assert health_cover_units(500_000) == Decimal(5)
    assert health_cover_units(1_000_000) == Decimal(10)
    assert health_cover_units(2_000_000) == Decimal(14)  # 10 + 10*0.4


def test_health_individual_baseline():
    # 600 * 5 lakh * 1.0 age * 1 floater * 1.0 tier2 = 3000; GST 540
    result = price("health", HEALTH, health_details())
    assert result.base_premium == Decimal("3000.00")
    assert result.gst == Decimal("540.00")
    assert result.total == Decimal("3540.00")
    assert result.coverage_days == 365


def test_health_family_floater_uses_eldest_and_loading():
    # eldest 40 -> 1.35; 3 members -> 1.9; tier 1 -> 1.15 ; 600*5=3000
    result = price("health", HEALTH, health_details(member_ages=[40, 36, 8], city_tier=1))
    assert result.base_premium == money(
        Decimal(3000) * Decimal("1.35") * Decimal("1.9") * Decimal("1.15")
    )


def test_health_risk_loadings_stack():
    plain = price("health", HEALTH, health_details()).base_premium
    loaded = price("health", HEALTH, health_details(smoker=True, pre_existing_conditions=True))
    assert loaded.base_premium == money(plain * Decimal("1.25") * Decimal("1.20"))


def test_health_premium_increases_with_age():
    premiums = [
        price("health", HEALTH, health_details(member_ages=[a])).total for a in (25, 40, 60)
    ]
    assert premiums == sorted(premiums)
    assert len(set(premiums)) == 3


@pytest.mark.parametrize(
    ("details", "reason"),
    [
        ({"sum_insured": 100_000}, "cover must be between"),
        ({"member_ages": [70]}, "maximum entry age"),
        ({"member_ages": [5]}, "child cannot be the only"),
    ],
)
def test_health_ineligibility(details, reason):
    with pytest.raises(Ineligible, match=reason):
        price("health", HEALTH, health_details(**details))


def test_senior_plan_rejects_young_family():
    senior = make_plan("s", "health", min_entry_age=55, max_entry_age=80)
    with pytest.raises(Ineligible, match="at least 55"):
        price("health", senior, health_details(member_ages=[40]))


# ---------------------------------------------------------------- life


def life_details(**kw):
    base = {
        "age": 30,
        "cover_amount": 10_000_000,
        "term_years": 20,
        "annual_income": 1_200_000,
        "smoker": False,
    }
    return {**base, **kw}


def test_life_baseline_with_high_cover_discount():
    # 120 * 100 lakh = 12000; age 30 -> 1; term 20 -> 1; >=1Cr -> 0.9 => 10800
    assert price("life", LIFE, life_details()).base_premium == Decimal("10800.00")


def test_life_smoker_pays_80_percent_more():
    plain = price("life", LIFE, life_details()).base_premium
    smoker = price("life", LIFE, life_details(smoker=True)).base_premium
    assert smoker == money(plain * Decimal("1.8"))


def test_life_short_term_floor():
    # term 5 => 1 + 0.012*(-15) = 0.82 (above 0.70 floor)
    result = price("life", LIFE, life_details(term_years=5, cover_amount=5_000_000))
    assert result.base_premium == money(Decimal(6000) * Decimal("0.82"))


@pytest.mark.parametrize(
    ("details", "reason"),
    [
        ({"cover_amount": 40_000_000, "annual_income": 1_000_000}, "25x annual income"),
        ({"age": 60, "term_years": 30}, "beyond age 85"),
        ({"age": 66}, "entry age must be between"),
    ],
)
def test_life_underwriting_rules(details, reason):
    with pytest.raises(Ineligible, match=reason):
        price("life", LIFE, life_details(**details))


# ---------------------------------------------------------------- motor


def motor_details(**kw):
    base = {
        "vehicle_value": 800_000,
        "vehicle_age_years": 1,
        "engine_cc": 1200,
        "ncb_percent": 0,
        "zero_depreciation": False,
        "city_tier": 2,
        "registration_number": "MH12AB1234",
    }
    return {**base, **kw}


@pytest.mark.parametrize(("cc", "tp"), [(999, 2094), (1000, 2094), (1497, 3416), (2000, 7897)])
def test_motor_third_party_tariff(cc, tp):
    assert motor_third_party(cc) == Decimal(tp)


def test_motor_baseline():
    # OD = 800000 * 2.4% = 19200; TP(1200cc) = 3416 => 22616
    assert price("motor", MOTOR, motor_details()).base_premium == Decimal("22616.00")


def test_motor_ncb_and_zero_dep():
    # OD 19200, NCB 50% -> 9600, zero dep 15% of 9600 = 1440, TP 3416 => 14456
    result = price("motor", MOTOR, motor_details(ncb_percent=50, zero_depreciation=True))
    assert result.base_premium == Decimal("14456.00")


def test_motor_zero_dep_not_for_old_cars():
    with pytest.raises(Ineligible, match="zero depreciation"):
        price("motor", MOTOR, motor_details(vehicle_age_years=7, zero_depreciation=True))


def test_motor_idv_out_of_range():
    with pytest.raises(Ineligible, match="cover must be between"):
        price("motor", MOTOR, motor_details(vehicle_value=9_000_000))


# ---------------------------------------------------------------- travel


def travel_details(**kw):
    base = {
        "destination": "europe",
        "trip_days": 10,
        "traveller_ages": [30, 65],
        "sum_insured": 2_500_000,
    }
    return {**base, **kw}


@pytest.mark.parametrize(("age", "f"), [(20, "1.0"), (41, "1.5"), (70, "2.2"), (75, "3.0")])
def test_travel_age_factors(age, f):
    assert travel_age_factor(age) == Decimal(f)


def test_travel_premium():
    # 90 * 10 days = 900; ages 1.0+2.2=3.2; europe 1.6; cover factor 1.0 => 4608
    assert price("travel", TRAVEL, travel_details()).base_premium == Decimal("4608.00")
    assert price("travel", TRAVEL, travel_details()).coverage_days == 10


def test_travel_destination_ordering():
    totals = [
        price("travel", TRAVEL, travel_details(destination=d)).total
        for d in ("asia", "europe", "usa_canada", "worldwide")
    ]
    assert totals == sorted(totals)


def test_travel_max_age():
    with pytest.raises(Ineligible, match="maximum entry age"):
        price("travel", TRAVEL, travel_details(traveller_ages=[30, 90]))


def test_money_rounds_half_up():
    assert money(Decimal("10.005")) == Decimal("10.01")
    assert money(Decimal("10.004")) == Decimal("10.00")
