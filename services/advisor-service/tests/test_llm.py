import json

import anthropic
import httpx2
import pytest

from app.llm import AIUnavailableError, credentials_configured
from app.tools import TOOLS, ToolExecutor
from insurehub_common.auth import CurrentUser
from tests.conftest import QUOTE, FakeBackend, make_advisor, response, text_block, tool_block

USER = CurrentUser(id="alice", email="a@example.com", role="customer", token="user-jwt")


def executor(backend=None):
    return ToolExecutor(backend or FakeBackend(), USER)


def test_chat_runs_tool_loop_with_user_token_and_returns_reply():
    health = {"member_ages": [34, 31], "sum_insured": 1000000, "city_tier": 1, "smoker": False,
              "pre_existing_conditions": False}  # fmt: skip
    advisor = make_advisor(
        [
            response(
                [text_block("Let me price that."), tool_block("quote_health", health)],
                stop_reason="tool_use",
            ),
            response([text_block("The cheapest plan is Plan cheap at ₹9,000.")]),
        ]
    )
    backend = FakeBackend()
    tools = executor(backend)
    result = advisor.chat([], "Quote health for me and my wife", tools)

    assert result.reply == "The cheapest plan is Plan cheap at ₹9,000."
    assert backend.calls[0] == ("create_quote", "health", health, "user-jwt")
    assert tools.used == ["quote_health"]
    assert tools.quotes[0]["quote_id"] == "q-new"
    assert result.usage.input_tokens == 200
    assert result.usage.cache_read_tokens == 160

    second = advisor.client.requests[1]["messages"]
    assert second[1]["role"] == "assistant"  # full content echoed back
    tool_msg = second[2]
    assert tool_msg["role"] == "user"
    assert tool_msg["content"][0]["tool_use_id"] == "tu_1"
    assert tool_msg["content"][0]["is_error"] is False
    assert json.loads(tool_msg["content"][0]["content"])["quote_id"] == "q-new"


def test_request_uses_current_model_and_recommended_settings():
    advisor = make_advisor([response([text_block("Hi")])])
    advisor.chat([], "hello", executor())
    req = advisor.client.requests[0]
    assert req["model"] == "claude-opus-5-5"
    assert req["thinking"] == {"type": "adaptive"}
    assert req["fallbacks"] == "default"
    assert req["betas"] == ["server-side-fallback-2026-07-01"]
    assert req["output_config"] == {"effort": "low"}
    assert req["cache_control"] == {"type": "ephemeral"}
    assert "tool_choice" not in req  # forced tool choice is not allowed on this model
    assert all(t["strict"] for t in req["tools"])
    assert "Hub" in req["system"]


def test_all_tools_have_strict_closed_schemas():
    names = {t["name"] for t in TOOLS}
    assert names == {"search_knowledge_base", "search_plans", "quote_health", "quote_life",
                     "quote_motor", "quote_travel", "get_my_policies", "get_my_claims"}  # fmt: skip
    for tool in TOOLS:
        schema = tool["input_schema"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])


def test_parallel_tool_calls_answered_in_one_message():
    advisor = make_advisor(
        [
            response(
                [tool_block("get_my_policies", {}, "a"), tool_block("get_my_claims", {}, "b")],
                stop_reason="tool_use",
            ),
            response([text_block("You have one active policy and no claims.")]),
        ]
    )
    advisor.chat([], "status?", executor())
    results = advisor.client.requests[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["a", "b"]


def test_tool_errors_are_reported_to_the_model():
    bad = {"member_ages": [30], "sum_insured": 5, "city_tier": 2, "smoker": False,
           "pre_existing_conditions": False}  # fmt: skip
    advisor = make_advisor(
        [
            response([tool_block("quote_health", bad)], stop_reason="tool_use"),
            response([text_block("Minimum cover is ₹1 lakh.")]),
        ]
    )
    advisor.chat([], "quote", executor())
    result = advisor.client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True
    assert "too small" in result["content"]


def test_upstream_outage_becomes_tool_error_not_crash():
    backend = FakeBackend()
    backend.down = True
    out = ToolExecutor(backend, USER).run("search_plans", {"category": "health"})
    assert out.is_error
    assert "temporarily unavailable" in out.content


def test_unknown_tool_is_an_error():
    assert executor().run("delete_everything", {}).is_error


def test_pause_turn_continues():
    advisor = make_advisor(
        [response([text_block("...")], stop_reason="pause_turn"), response([text_block("Done")])]
    )
    assert advisor.chat([], "hi", executor()).reply == "Done"
    assert len(advisor.client.requests) == 2


def test_refusal_gives_polite_scope_message():
    advisor = make_advisor([response([], stop_reason="refusal")])
    reply = advisor.chat([], "x", executor()).reply
    assert "can't help" in reply
    assert "insurance" in reply
    assert len(advisor.client.requests) == 1  # no retry loop on refusal


def test_round_budget_forces_final_answer_without_tools(monkeypatch):
    loop = [response([tool_block("search_plans", {"category": "life"}, f"t{i}")],
                     stop_reason="tool_use") for i in range(6)]  # fmt: skip
    advisor = make_advisor([*loop, response([text_block("Here is what I found.")])])
    result = advisor.chat([], "tell me everything", executor())
    assert result.reply == "Here is what I found."
    assert advisor.client.requests[-1]["tool_choice"] == {"type": "none"}


def _request():
    return httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (anthropic.APIConnectionError(request=_request()), "connection"),
        (anthropic.APITimeoutError(request=_request()), "timeout"),
        (
            anthropic.RateLimitError(
                "slow down", response=httpx2.Response(429, request=_request()), body=None
            ),
            "rate_limited",
        ),
        (
            anthropic.AuthenticationError(
                "bad key", response=httpx2.Response(401, request=_request()), body=None
            ),
            "auth",
        ),
        (
            anthropic.InternalServerError(
                "boom", response=httpx2.Response(529, request=_request()), body=None
            ),
            "api_529",
        ),
    ],
)
def test_api_errors_map_to_ai_unavailable(error, reason):
    advisor = make_advisor([error])
    with pytest.raises(AIUnavailableError) as exc:
        advisor.chat([], "hi", executor())
    assert exc.value.reason == reason


def test_recommend_uses_structured_output():
    payload = {"summary": "Go with Plan best.", "questions_to_consider": [],
               "picks": [{"offer_id": "best", "headline": "Best overall", "why": ["x"],
                          "watch_out": []}]}  # fmt: skip
    advisor = make_advisor([response([text_block(json.dumps(payload))])])
    result = advisor.recommend({"offers": QUOTE["offers"]})
    assert result.data == payload
    req = advisor.client.requests[0]
    assert req["output_config"]["effort"] == "medium"
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert req["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert "tools" not in req


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_recommend_bad_stops_raise(stop):
    with pytest.raises(AIUnavailableError):
        make_advisor([response([text_block("{")], stop_reason=stop)]).recommend({})


def test_recommend_invalid_json_raises():
    with pytest.raises(AIUnavailableError, match="bad_output"):
        make_advisor([response([text_block("not json")])]).recommend({})


def test_credentials_detection(monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    assert not credentials_configured(settings)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert credentials_configured(settings)
