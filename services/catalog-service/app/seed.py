"""Demo catalog. All insurers and plans are fictional."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Insurer, Plan

LAKH = 100_000
CRORE = 100 * LAKH

INSURERS = [
    ("aegis", "Aegis Shield General", 98.2, 4.5, "#1d4ed8"),
    ("blueriver", "BlueRiver Life", 99.1, 4.6, "#0e7490"),
    ("northstar", "Northstar Assurance", 96.4, 4.2, "#7c3aed"),
    ("lotus", "Lotus Health Cover", 97.5, 4.4, "#db2777"),
    ("harbor", "Harbor Mutual", 95.8, 4.1, "#b45309"),
    ("summit", "Summit General", 94.9, 4.0, "#15803d"),
]

# (insurer_slug, category, name, base_rate, min_cover, max_cover, min_age, max_age,
#  waiting_months, network_hospitals, features)
PLANS = [
    ("aegis", "health", "Family Shield Plus", 620, 3 * LAKH, 1 * CRORE, 18, 65, 24, 9800,
     ["No room rent limit", "100% restore benefit", "Free annual health check-up",
      "Day-care procedures covered"]),
    ("lotus", "health", "Lotus Complete Care", 580, 5 * LAKH, 2 * CRORE, 18, 65, 36, 11200,
     ["Single private room", "Unlimited restore", "AYUSH treatment covered",
      "No claim bonus up to 100%"]),
    ("northstar", "health", "Northstar Health Essential", 450, 2 * LAKH, 25 * LAKH, 18, 60, 48,
     7400, ["Room rent up to 1% of sum insured", "Ambulance cover", "Pre/post hospitalisation"]),
    ("harbor", "health", "Harbor Senior Secure", 980, 3 * LAKH, 25 * LAKH, 55, 80, 12, 6800,
     ["Designed for 55+", "Pre-existing diseases after 12 months", "Domiciliary care"]),
    ("aegis", "life", "Aegis Term Protect", 125, 25 * LAKH, 5 * CRORE, 18, 65, 0, None,
     ["Accidental death benefit", "Terminal illness payout", "Premium waiver on disability"]),
    ("blueriver", "life", "BlueRiver Smart Term", 112, 50 * LAKH, 10 * CRORE, 18, 60, 0, None,
     ["Return of premium option", "Critical illness rider", "Whole-life cover to 99"]),
    ("northstar", "life", "Northstar Life Secure", 118, 25 * LAKH, 3 * CRORE, 18, 65, 0, None,
     ["Joint life cover", "Monthly income payout option"]),
    ("harbor", "life", "Harbor iProtect", 132, 10 * LAKH, 2 * CRORE, 18, 65, 0, None,
     ["Instant policy issuance", "Spouse cover add-on", "Tax benefit u/s 80C"]),
    ("aegis", "motor", "Aegis Car Secure", 2.4, 1 * LAKH, 50 * LAKH, 18, 99, 0, None,
     ["Zero depreciation add-on", "24x7 roadside assistance", "5,200 cashless garages"]),
    ("northstar", "motor", "Northstar Drive Smart", 2.1, 1 * LAKH, 40 * LAKH, 18, 99, 0, None,
     ["Engine protect add-on", "Pay-as-you-drive discount", "3,900 cashless garages"]),
    ("summit", "motor", "Summit Motor Shield", 2.6, 1 * LAKH, 60 * LAKH, 18, 99, 0, None,
     ["Consumables cover", "Key replacement", "Doorstep claim inspection"]),
    ("harbor", "motor", "Harbor Auto Plus", 2.3, 1 * LAKH, 35 * LAKH, 18, 99, 0, None,
     ["NCB protection", "Return to invoice add-on"]),
    ("summit", "travel", "Summit Globe Trotter", 95, 25 * LAKH, 2 * CRORE, 1, 80, 0, None,
     ["Covid-19 hospitalisation", "Trip cancellation", "Lost passport assistance"]),
    ("aegis", "travel", "Aegis Travel Easy", 80, 25 * LAKH, 1 * CRORE, 1, 70, 0, None,
     ["Flight delay cash", "Baggage loss", "Emergency evacuation"]),
    ("lotus", "travel", "Lotus Journey Care", 88, 50 * LAKH, 2 * CRORE, 1, 85, 0, None,
     ["Pre-existing condition emergencies", "Home burglary while travelling"]),
]  # fmt: skip


def seed(db: Session) -> int:
    """Idempotent: does nothing if insurers already exist. Returns number of plans created."""
    if db.scalar(select(Insurer).limit(1)):
        return 0
    by_slug: dict[str, Insurer] = {}
    for slug, name, csr, rating, color in INSURERS:
        insurer = Insurer(
            slug=slug, name=name, claim_settlement_ratio=csr, rating=rating, brand_color=color
        )
        db.add(insurer)
        by_slug[slug] = insurer
    db.flush()
    for slug, cat, name, rate, min_c, max_c, min_a, max_a, wait, network, features in PLANS:
        db.add(
            Plan(
                insurer_id=by_slug[slug].id,
                category=cat,
                name=name,
                base_rate=rate,
                min_cover=min_c,
                max_cover=max_c,
                min_entry_age=min_a,
                max_entry_age=max_a,
                waiting_period_months=wait,
                network_hospitals=network,
                features=features,
            )
        )
    db.commit()
    return len(PLANS)
