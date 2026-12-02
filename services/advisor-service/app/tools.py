"""Tools the chat assistant may call. All are READ-ONLY (or create a free, non-binding quote) and
run with the end user's own token, so the model can never see or change anything the user couldn't.

Schemas are `strict: true` so tool inputs always match. Value ranges are enforced by
quote-service; out-of-range input comes back to the model as an is_error tool_result to fix.
"""

import json
from dataclasses import dataclass, field
from typing import Any

from app.clients import Backend, BackendError
from app.rag.answering import search_result_blocks
from app.rag.index import Hit, KnowledgeIndex
from insurehub_common.auth import CurrentUser
from insurehub_common.http import UpstreamError


def _tool(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


_AGES = {"type": "array", "items": {"type": "integer"}}
_TIER = {
    "type": "integer",
    "enum": [1, 2, 3],
    "description": "1 = metro, 2 = tier-2 city, 3 = tier-3/rural",
}

TOOLS: list[dict[str, Any]] = [
    _tool(
        "search_knowledge_base",
        "Search InsureHub's knowledge base: policy wordings of every plan (cover, limits, waiting "
        "periods, exclusions, add-ons), guides to health, term life, car and travel insurance, the "
        "claims process and documents, tax benefits (80C, 80D, 10(10D)), InsureHub rules (free "
        "look, cancellation, payments) and a glossary. Returns the most relevant passages to cite. "
        "Use it for any question about what a plan covers or how insurance or InsureHub works.",
        {
            "query": {
                "type": "string",
                "description": "A focused search query, e.g. 'Lotus Complete Care pre-existing "
                "disease waiting period'",
            },
            "category": {
                "type": "string",
                "enum": ["health", "life", "motor", "travel", "any"],
                "description": "Restrict to one insurance type, or 'any'",
            },
        },
    ),
    _tool(
        "search_plans",
        "List the active insurance plans in one category with insurer, cover range, entry ages, "
        "claim settlement ratio, rating and key features. Use it to answer questions about what "
        "plans exist or what a plan covers. It does not return prices - use a quote tool for that.",
        {"category": {"type": "string", "enum": ["health", "life", "motor", "travel"]}},
    ),
    _tool(
        "quote_health",
        "Price every health plan for a family. Returns offers sorted by premium (INR/year incl. "
        "18% GST) plus plans the family is not eligible for, with reasons.",
        {
            "member_ages": {**_AGES, "description": "Ages of everyone to cover, 1-6 people, 0-99"},
            "sum_insured": {"type": "integer", "description": "INR, 100000-50000000"},
            "city_tier": _TIER,
            "smoker": {"type": "boolean"},
            "pre_existing_conditions": {"type": "boolean"},
        },
    ),
    _tool(
        "quote_life",
        "Price every term life plan. Cover may be at most 25x annual income and age + term <= 85.",
        {
            "age": {"type": "integer", "description": "18-70"},
            "cover_amount": {"type": "integer", "description": "INR, 500000-200000000"},
            "term_years": {"type": "integer", "description": "5-40"},
            "annual_income": {"type": "integer", "description": "INR per year"},
            "smoker": {"type": "boolean"},
        },
    ),
    _tool(
        "quote_motor",
        "Price every car insurance plan (own damage + third party).",
        {
            "registration_number": {
                "type": "string",
                "description": "Indian format without spaces, e.g. MH12AB1234",
            },
            "vehicle_value": {"type": "integer", "description": "IDV in INR, 50000-10000000"},
            "vehicle_age_years": {"type": "integer", "description": "0-15"},
            "engine_cc": {"type": "integer", "description": "600-6000"},
            "ncb_percent": {"type": "integer", "enum": [0, 20, 25, 35, 45, 50]},
            "zero_depreciation": {"type": "boolean"},
            "city_tier": _TIER,
        },
    ),
    _tool(
        "quote_travel",
        "Price every international travel plan for a trip.",
        {
            "destination": {
                "type": "string",
                "enum": ["asia", "europe", "usa_canada", "worldwide"],
            },
            "trip_days": {"type": "integer", "description": "1-180"},
            "traveller_ages": {**_AGES, "description": "1-6 travellers"},
            "sum_insured": {"type": "integer", "description": "INR, 500000-50000000"},
        },
    ),
    _tool(
        "get_my_policies",
        "The signed-in customer's own policies (status, cover, premium, validity).",
        {},
    ),
    _tool("get_my_claims", "The signed-in customer's own claims and their status.", {}),
]

QUOTE_TOOLS = {"quote_health": "health", "quote_life": "life", "quote_motor": "motor",
               "quote_travel": "travel"}  # fmt: skip


@dataclass
class ToolResult:
    content: str | list[dict[str, Any]]  # a list holds search_result blocks for citations
    is_error: bool = False


@dataclass
class ToolExecutor:
    backend: Backend
    user: CurrentUser
    kb: KnowledgeIndex | None = None
    top_k: int = 5
    quotes: list[dict[str, Any]] = field(default_factory=list)  # surfaced to the UI as cards
    used: list[str] = field(default_factory=list)
    passages: dict[str, Hit] = field(default_factory=dict)  # source id -> passage, for citations

    def search_kb(self, query: str, category: str | None = None) -> list[Hit]:
        if self.kb is None:
            return []
        hits = self.kb.search(query, k=self.top_k, category=category)
        for hit in hits:
            self.passages.setdefault(hit.source, hit)
        return hits

    def run(self, name: str, tool_input: dict[str, Any]) -> ToolResult:
        self.used.append(name)
        if name == "search_knowledge_base":
            category = tool_input.get("category")
            hits = self.search_kb(
                str(tool_input.get("query", "")), None if category == "any" else category
            )
            if not hits:
                return ToolResult("No relevant passages in the InsureHub knowledge base.")
            return ToolResult(search_result_blocks(hits))
        try:
            data = self._dispatch(name, tool_input)
        except BackendError as exc:
            return ToolResult(json.dumps({"error": exc.detail}, default=str), is_error=True)
        except UpstreamError as exc:
            return ToolResult(
                json.dumps({"error": f"{exc.service} is temporarily unavailable"}), is_error=True
            )
        except (KeyError, TypeError, ValueError) as exc:
            return ToolResult(json.dumps({"error": f"bad input: {exc}"}), is_error=True)
        return ToolResult(json.dumps(data, default=str))

    def _dispatch(self, name: str, tool_input: dict[str, Any]) -> Any:
        if name == "search_plans":
            return [compact_plan(p) for p in self.backend.plans(tool_input["category"])]
        if name in QUOTE_TOOLS:
            quote = self.backend.create_quote(QUOTE_TOOLS[name], tool_input, self.user.token)
            self.quotes.append(quote_card(quote))
            return compact_quote(quote)
        if name == "get_my_policies":
            return [compact_policy(p) for p in self.backend.my_policies(self.user.token)]
        if name == "get_my_claims":
            return [compact_claim(c) for c in self.backend.my_claims(self.user.token)]
        raise ValueError(f"unknown tool {name}")


# ---------------------------------------------------------------- compact views (token budget)


def compact_plan(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "plan": p["name"],
        "insurer": p["insurer"]["name"],
        "claim_settlement_ratio": p["insurer"]["claim_settlement_ratio"],
        "rating": p["insurer"]["rating"],
        "cover_range_inr": [p["min_cover"], p["max_cover"]],
        "entry_age": [p["min_entry_age"], p["max_entry_age"]],
        "waiting_period_months": p.get("waiting_period_months"),
        "network_hospitals": p.get("network_hospitals"),
        "features": p.get("features", []),
    }


def compact_offer(o: dict[str, Any]) -> dict[str, Any]:
    return {
        "offer_id": o["id"],
        "plan": o["plan_name"],
        "insurer": o["insurer"]["name"],
        "total_premium_inr": o["total_premium"],
        "cover_inr": o["cover_amount"],
        "claim_settlement_ratio": o["insurer"]["claim_settlement_ratio"],
        "rating": o["insurer"]["rating"],
        "features": o.get("features", []),
        "network_hospitals": o.get("network_hospitals"),
    }


def compact_quote(q: dict[str, Any]) -> dict[str, Any]:
    return {
        "quote_id": q["id"],
        "category": q["category"],
        "offers_sorted_by_premium": [compact_offer(o) for o in q["offers"][:6]],
        "not_eligible": [f"{i['plan_name']}: {i['reason']}" for i in q.get("ineligible", [])],
    }


def quote_card(q: dict[str, Any]) -> dict[str, Any]:
    offers = q.get("offers", [])
    return {
        "quote_id": q["id"],
        "category": q["category"],
        "offer_count": len(offers),
        "best_premium": offers[0]["total_premium"] if offers else None,
        "best_plan": offers[0]["plan_name"] if offers else None,
    }


def compact_policy(p: dict[str, Any]) -> dict[str, Any]:
    return {k: p.get(k) for k in ("policy_number", "plan_name", "insurer_name", "category",
                                  "status", "cover_amount", "premium", "start_date", "end_date",
                                  "within_free_look")}  # fmt: skip


def compact_claim(c: dict[str, Any]) -> dict[str, Any]:
    return {k: c.get(k) for k in ("claim_number", "policy_number", "claim_type", "status",
                                  "amount_claimed", "approved_amount", "decision_note",
                                  "incident_date")}  # fmt: skip
