import pytest

from app.fallback import _fmt, chat_offline, recommend_offline, score_offers
from app.tools import ToolExecutor
from insurehub_common.auth import CurrentUser
from tests.conftest import KB, QUOTE, FakeBackend

USER = CurrentUser(id="alice", email="a@example.com", role="customer", token="jwt")


def test_budget_needs_favour_cheapest():
    ranked = [o["id"] for _, o in score_offers(QUOTE["offers"], "cheapest possible, tight budget")]
    assert ranked[0] == "cheap"


def test_feature_needs_change_the_ranking():
    ranked = [o["id"] for _, o in score_offers(QUOTE["offers"], "private room and ayush")]
    assert ranked[0] == "pricey"


def test_default_balances_price_and_claims():
    ranked = [o["id"] for _, o in score_offers(QUOTE["offers"], "")]
    assert ranked[0] == "best"


def test_recommend_offline_shape_and_facts():
    data = recommend_offline(QUOTE, "no room rent limit please")
    assert len(data["picks"]) == 3
    top = data["picks"][0]
    assert top["offer_id"] == "best"
    assert any("room rent" in w.lower() for w in top["why"])
    pricey = next(p for p in data["picks"] if p["offer_id"] == "pricey")
    assert any("more per year" in w for w in pricey["watch_out"])
    assert "Plan best" in data["summary"]


def test_recommend_offline_with_no_offers():
    data = recommend_offline({**QUOTE, "offers": []}, "")
    assert data["picks"] == []
    assert "None of the plans" in data["summary"]


@pytest.mark.parametrize(("amount", "text"), [(999, "₹999"), (12345, "₹12,345"),
                                              (1234567, "₹12,34,567")])  # fmt: skip
def test_indian_number_format(amount, text):
    assert _fmt(amount) == text


def tools(backend=None):
    return ToolExecutor(backend or FakeBackend(), USER, kb=KB)


@pytest.mark.parametrize(
    ("message", "expected", "doc"),
    [
        ("Can I cancel my policy after buying it?", "15 days", "insurehub-policies"),
        ("how do I file a claim?", "File a claim", "claims-guide"),
        ("what is the no claim bonus on a car?", "claim-free year", "motor-insurance-guide"),
        ("explain zero depreciation cover", "depreciation", "motor-insurance-guide"),
        ("What is the 80D deduction for senior citizen parents?", "50,000", "tax-benefits"),
    ],
)
def test_offline_answers_come_from_the_knowledge_base(message, expected, doc):
    t = tools()
    reply, cited = chat_offline(message, t)
    assert expected in reply
    assert cited
    assert t.passages[cited[0]].doc_id == doc


def test_offline_off_topic_gets_help_text():
    reply, cited = chat_offline("weather today?", tools())
    assert "basic mode" in reply
    assert cited == []


def test_offline_lists_plans_policies_and_claims():
    t = tools()
    assert "Family Shield Plus" in chat_offline("show me health plans", t)[0]
    assert "IH-1" in chat_offline("what are my policies", t)[0]
    assert "haven't filed" in chat_offline("my claims", t)[0]
    assert t.used == ["search_plans", "get_my_policies", "get_my_claims"]


def test_category_words_need_word_boundaries():
    # "Care" in a plan name must not be read as "car" (motor).
    reply, _ = chat_offline("Lotus Complete Care pre-existing waiting period", tools())
    assert "36 months" in reply


def test_offline_handles_outage():
    backend = FakeBackend()
    backend.down = True
    assert "temporarily unavailable" in chat_offline("show car plans", tools(backend))[0]
