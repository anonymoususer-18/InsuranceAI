"""Deterministic offline engine: used when Claude is not configured or unavailable.

Produces the same response shapes as the AI path so the UI never has to care which one ran.
Pure functions (plus the read-only ToolExecutor) — fully unit-tested.
"""

import json
import re
from typing import Any

from app.rag.answering import extractive_answer
from app.tools import ToolExecutor

# needs keyword -> words that may appear in plan features
NEED_SYNONYMS: dict[str, list[str]] = {
    "room": ["room"],
    "cashless": ["cashless", "hospitals"],
    "restore": ["restore"],
    "checkup": ["check-up", "health check"],
    "ayush": ["ayush"],
    "senior": ["55+", "senior"],
    "parents": ["55+", "senior", "pre-existing"],
    "pre-existing": ["pre-existing"],
    "diabetes": ["pre-existing"],
    "critical": ["critical illness"],
    "return": ["return of premium"],
    "accident": ["accidental"],
    "disability": ["disability"],
    "spouse": ["spouse", "joint life"],
    "tax": ["tax"],
    "zero": ["zero depreciation"],
    "depreciation": ["zero depreciation"],
    "roadside": ["roadside"],
    "engine": ["engine"],
    "garage": ["garages"],
    "ncb": ["ncb"],
    "covid": ["covid"],
    "cancel": ["cancellation"],
    "baggage": ["baggage"],
    "delay": ["delay"],
    "passport": ["passport"],
}
BUDGET_WORDS = re.compile(
    r"\b(cheap|cheapest|budget|afford|low(est)? (premium|price|cost))\b", re.I
)


def _need_terms(needs: str) -> list[str]:
    text = needs.lower()
    terms: list[str] = []
    for key, synonyms in NEED_SYNONYMS.items():
        if key in text:
            terms.extend(synonyms)
    return sorted(set(terms))


def score_offers(offers: list[dict[str, Any]], needs: str) -> list[tuple[float, dict[str, Any]]]:
    if not offers:
        return []
    cheapest = min(o["total_premium"] for o in offers)
    terms = _need_terms(needs)
    budget = bool(BUDGET_WORDS.search(needs))
    if budget:
        w_price, w_csr, w_rating, w_feat = 0.6, 0.15, 0.1, 0.15
    elif terms:  # explicit needs: matching them matters more than a small price gap
        w_price, w_csr, w_rating, w_feat = 0.3, 0.2, 0.1, 0.4
    else:
        w_price, w_csr, w_rating, w_feat = 0.4, 0.25, 0.15, 0.2
    scored = []
    for o in offers:
        features = " ".join(o.get("features", [])).lower()
        matched = sum(1 for t in terms if t in features)
        feat = matched / len(terms) if terms else 0.5
        csr = max(0.0, min(1.0, (o["insurer"]["claim_settlement_ratio"] - 90) / 10))
        score = (
            w_price * (cheapest / o["total_premium"])
            + w_csr * csr
            + w_rating * (o["insurer"]["rating"] / 5)
            + w_feat * feat
        )
        scored.append((round(score, 4), o))
    scored.sort(key=lambda s: (-s[0], s[1]["total_premium"]))
    return scored


def _fmt(amount: float) -> str:
    whole = round(amount)
    s = str(whole)
    if len(s) > 3:  # Indian grouping: 12,34,567
        head, tail = s[:-3], s[-3:]
        head = ",".join(re.findall(r"\d{1,2}", head[::-1]))[::-1]
        s = f"{head},{tail}"
    return f"₹{s}"


def recommend_offline(quote: dict[str, Any], needs: str) -> dict[str, Any]:
    offers = quote.get("offers", [])
    scored = score_offers(offers, needs)[:3]
    if not scored:
        return {
            "summary": "None of the plans are available for these details. Try a different "
            "cover amount or check the eligibility reasons shown under the results.",
            "picks": [],
            "questions_to_consider": [],
        }
    cheapest = min(o["total_premium"] for o in offers)
    best_csr = max(o["insurer"]["claim_settlement_ratio"] for o in offers)
    terms = _need_terms(needs)
    picks = []
    for rank, (_, o) in enumerate(scored, 1):
        why = [f"{_fmt(o['total_premium'])} including GST for {_fmt(o['cover_amount'])} cover"]
        if o["total_premium"] == cheapest:
            why.append("Lowest premium of all eligible plans")
        csr = o["insurer"]["claim_settlement_ratio"]
        why.append(
            f"{o['insurer']['name']} settles {csr}% of claims (rated {o['insurer']['rating']}/5)"
        )
        matched = [f for f in o.get("features", []) if any(t in f.lower() for t in terms)]
        why.extend(f"Matches what you asked for: {f}" for f in matched[:2])
        if not matched and o.get("features"):
            why.append(f"Includes {o['features'][0].lower()}")
        watch = []
        if o["total_premium"] > cheapest * 1.15:
            watch.append(f"{_fmt(o['total_premium'] - cheapest)} more per year than the cheapest")
        if csr < best_csr - 2:
            watch.append(f"Claim settlement ratio is below the best available ({best_csr}%)")
        headline = {1: "Best overall match", 2: "Strong alternative", 3: "Also worth a look"}[rank]
        picks.append({"offer_id": o["id"], "headline": headline, "why": why, "watch_out": watch})
    top = scored[0][1]
    summary = (
        f"{top['plan_name']} from {top['insurer']['name']} is the best balance of price, claim "
        f"record and features for what you described."
    )
    return {
        "summary": summary,
        "picks": picks,
        "questions_to_consider": [
            "Is the cover amount enough for treatment costs in your city?",
            "Do you need any add-ons or riders that are not listed here?",
        ],
    }


# ---------------------------------------------------------------- chat

CATEGORY_WORDS = {
    "health": re.compile(r"health|medical|hospital|mediclaim|family floater", re.I),
    "life": re.compile(r"\bterm\b|\blife\b", re.I),
    "motor": re.compile(r"\bcars?\b|\bmotor\b|\bvehicles?\b", re.I),
    "travel": re.compile(r"\btravel|\btrips?\b|\babroad\b|\bvisa\b", re.I),
}
# "Show me my policies" is a data request; "Can I cancel my policy?" is a knowledge question.
# Only a viewing verb (or the bare phrase) routes to the user's own records.
_VIEW = r"\b(?:show|list|view|see|check|display|what are|where are)\b[^.?!]{0,20}"
_MY_POLICIES = re.compile(
    _VIEW + r"\bmy (?:policies|policy|covers?)\b|^\s*my (?:policies|policy)\s*[?.!]?\s*$", re.I
)
_MY_CLAIMS = re.compile(
    _VIEW + r"\bmy claims?\b|^\s*my claims?\s*[?.!]?\s*$|\bclaim status\b", re.I
)
# Bounded gap, no nested quantifiers: linear time.
_LIST_PLANS = re.compile(r"\b(?:show|list|compare|which|what)\b[^.?!]{0,40}\bplans?\b", re.I)


def chat_offline(message: str, tools: ToolExecutor) -> tuple[str, list[str]]:
    """Rule-based chat. Returns (reply, cited knowledge-base sources)."""
    text = message.strip()
    if _MY_POLICIES.search(text):
        result = tools.run("get_my_policies", {})
        return (_format_policies(result.content) if not result.is_error else _unavailable()), []
    if _MY_CLAIMS.search(text):
        result = tools.run("get_my_claims", {})
        return (_format_claims(result.content) if not result.is_error else _unavailable()), []

    category = next((c for c, pattern in CATEGORY_WORDS.items() if pattern.search(text)), None)
    if category and _LIST_PLANS.search(text):
        return _plans_reply(category, tools), []

    # RAG, offline flavour: retrieve passages and quote the most relevant sentences.
    hits = tools.search_kb(text, category)
    if hits:
        cited = [h.source for h in hits[:2]]
        return extractive_answer(text, hits, idf=tools.kb.bm25.idf if tools.kb else None), cited
    if category:
        return _plans_reply(category, tools), []
    return (
        "I'm running in basic mode right now. I can answer questions from InsureHub's documents "
        "(cover, waiting periods, exclusions, claims, tax benefits), list plans in a category, or "
        "show your policies and claims. For prices, use the quote forms on the Health, Term Life, "
        "Car or Travel pages."
    ), []


def _plans_reply(category: str, tools: ToolExecutor) -> str:
    result = tools.run("search_plans", {"category": category})
    if result.is_error:
        return _unavailable()
    return _format_plans(category, str(result.content))


def _unavailable() -> str:
    return "That information is temporarily unavailable. Please try again in a moment."


def _format_plans(category: str, content: str) -> str:
    plans = json.loads(content)
    lines = [f"Here are the {category} plans on InsureHub:"]
    for p in plans:
        lines.append(
            f"- {p['plan']} ({p['insurer']}): claim settlement {p['claim_settlement_ratio']}%, "
            f"{', '.join(p['features'][:2]).lower()}"
        )
    lines.append(f"Use the {category.title()} quote form to see prices for your details.")
    return "\n".join(lines)


def _format_policies(content: str) -> str:
    policies = json.loads(content)
    if not policies:
        return "You don't have any policies yet. Pick a category above to compare plans."
    lines = ["Your policies:"]
    for p in policies:
        lines.append(
            f"- {p['policy_number']}: {p['plan_name']} ({p['insurer_name']}), "
            f"{p['status'].replace('_', ' ').lower()}, premium {_fmt(p['premium'])}"
        )
    return "\n".join(lines)


def _format_claims(content: str) -> str:
    claims = json.loads(content)
    if not claims:
        return "You haven't filed any claims. You can file one from an active policy in My account."
    lines = ["Your claims:"]
    for c in claims:
        lines.append(
            f"- {c['claim_number']} on {c['policy_number']}: "
            f"{c['status'].replace('_', ' ').lower()}, claimed {_fmt(c['amount_claimed'])}"
        )
    return "\n".join(lines)
