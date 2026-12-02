import os

os.environ["JWT_SECRET"] = "test-only-jwt-secret-0123456789abcdef"
os.environ["INTERNAL_SERVICE_TOKEN"] = "test-only-internal-token"
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": "sqlite://",
        # RAG: deterministic, model-free embeddings in unit tests (the real bge model is
        # exercised by the retrieval eval: python -m app.rag.eval).
        "RAG_EMBEDDER": "hash",
        "RAG_MIN_DENSE": "0.2",
    }
)
# Tests must never call the real API, whatever is configured on the machine.
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
os.environ.pop("ANTHROPIC_PROFILE", None)

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.clients import BackendError, get_backend
from app.config import get_settings
from app.db import Base, engine
from app.llm import ClaudeAdvisor
from app.main import app
from app.rag.chunking import load_corpus
from app.rag.embeddings import HashingEmbedder
from app.rag.index import KnowledgeIndex
from app.routes import get_advisor
from insurehub_common.auth import create_access_token

KNOWLEDGE_DIR = Path(__file__).resolve().parents[1] / "knowledge"
# The real corpus, indexed with the deterministic hashing embedder (fast, no model download).
# Hashing is not semantic: measured off-topic max similarity 0.19, so the gate sits at 0.20 and
# relevant queries are served mainly by the strong-keyword path. The real model is evaluated by
# `python -m app.rag.eval` (gate 0.60 for bge-small).
KB = KnowledgeIndex.build(load_corpus(KNOWLEDGE_DIR), HashingEmbedder(), min_dense=0.2)


def insurer(name, rating=4.5, csr=98.0):
    return {"id": name, "name": name, "rating": rating, "claim_settlement_ratio": csr,
            "brand_color": "#123"}  # fmt: skip


def offer(oid, premium, ins, features=(), cover=1_000_000):
    return {
        "id": oid,
        "plan_id": f"p-{oid}",
        "plan_name": f"Plan {oid}",
        "insurer": ins,
        "cover_amount": cover,
        "base_premium": premium,
        "gst": 0,
        "total_premium": premium,
        "coverage_days": 365,
        "breakdown": [],
        "features": list(features),
        "network_hospitals": 5000,
    }


QUOTE = {
    "id": "q1",
    "category": "health",
    "details": {"member_ages": [34, 31], "sum_insured": 1_000_000},
    "expired": False,
    "offers": [
        offer("cheap", 9000, insurer("Budget Co", 4.0, 95.0), ["Room rent up to 1%"]),
        offer(
            "best",
            11000,
            insurer("Aegis", 4.6, 98.5),
            ["No room rent limit", "100% restore benefit"],
        ),
        offer(
            "pricey",
            15000,
            insurer("Lux", 4.4, 97.0),
            ["Single private room", "AYUSH treatment covered"],
        ),
    ],
    "ineligible": [{"plan_id": "s", "plan_name": "Senior", "insurer_name": "H", "reason": "55+"}],
}
PLAN = {
    "name": "Family Shield Plus",
    "insurer": insurer("Aegis"),
    "min_cover": 300000,
    "max_cover": 10000000,
    "min_entry_age": 18,
    "max_entry_age": 65,
    "waiting_period_months": 24,
    "network_hospitals": 9800,
    "features": ["No room rent limit", "100% restore benefit"],
}


class FakeBackend:
    def __init__(self):
        self.calls = []
        self.quotes = {"q1": QUOTE}
        self.down = False

    def _record(self, *args):
        self.calls.append(args)
        if self.down:
            from insurehub_common.http import UpstreamError

            raise UpstreamError("catalog-service", "unavailable")

    def plans(self, category=None):
        self._record("plans", category)
        return [PLAN]

    def create_quote(self, category, details, token):
        self._record("create_quote", category, details, token)
        if details.get("sum_insured", 1) < 100000:
            raise BackendError(422, [{"loc": ["sum_insured"], "msg": "too small"}])
        return {**QUOTE, "id": "q-new", "category": category}

    def get_quote(self, quote_id, token):
        self._record("get_quote", quote_id, token)
        if quote_id not in self.quotes:
            raise BackendError(404, "quote_not_found")
        return self.quotes[quote_id]

    def my_policies(self, token):
        self._record("my_policies", token)
        return [{"policy_number": "IH-1", "plan_name": "Plan best", "insurer_name": "Aegis",
                 "category": "health", "status": "ACTIVE", "premium": 11000}]  # fmt: skip

    def my_claims(self, token):
        self._record("my_claims", token)
        return []


# ---------------------------------------------------------------- fake Anthropic client


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def tool_block(name, tool_input, tid="tu_1"):
    return SimpleNamespace(type="tool_use", name=name, input=tool_input, id=tid)


def response(content, stop_reason="end_turn", usage=(100, 20, 80)):
    return SimpleNamespace(
        content=content,
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=usage[0], output_tokens=usage[1], cache_read_input_tokens=usage[2]
        ),
    )


class FakeMessages:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def create(self, **params):
        # deep-ish copy of messages so later appends don't rewrite history we assert on
        self.requests.append({**params, "messages": list(params.get("messages", []))})
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeAnthropic:
    def __init__(self, script):
        self.beta = SimpleNamespace(messages=FakeMessages(script))

    @property
    def requests(self):
        return self.beta.messages.requests


def make_advisor(script):
    return ClaudeAdvisor(FakeAnthropic(script), get_settings())


@pytest.fixture
def backend():
    return FakeBackend()


@pytest.fixture
def client(backend):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    app.dependency_overrides[get_backend] = lambda: backend
    app.dependency_overrides[get_advisor] = lambda: None
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def use_advisor(advisor):
    app.dependency_overrides[get_advisor] = lambda: advisor


def auth(user_id="alice", role="customer"):
    token = create_access_token(user_id=user_id, email=f"{user_id}@example.com", role=role)
    return {"Authorization": f"Bearer {token}"}
