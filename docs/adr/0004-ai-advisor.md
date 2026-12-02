# ADR 0004 — AI advisor service (Claude)

**Status:** Accepted

## Context
Customers struggle to choose between similar plans and have questions outside a form's scope.
We want an AI assistant and AI recommendations without letting a model invent prices, see other
customers' data, or take actions with financial consequences.

## Decision
- A 7th microservice, `advisor-service`, owns all AI features. Only `app/llm.py` talks to Claude
  (Anthropic Python SDK, Messages API, model `claude-opus-5-5`, adaptive thinking, explicit effort,
  prompt caching, server-side refusal fallbacks).
- **Recommendations are a workflow, not an agent.** Our code prices the plans (quote-service), then
  one Claude call with a JSON-schema structured output ranks and explains them. Picks are
  re-joined to our own offer data; unknown ids are dropped.
- **Chat is a tool-use loop we host** (rather than Managed Agents) because every tool is an
  in-process call to our own services that must carry the end user's JWT, and the loop must be
  bounded and testable offline. Tools are read-only (quotes are free and non-binding). Buying,
  paying and claiming stay in the normal UI flows.
- **Graceful degradation.** No credentials, API errors, refusals or invalid output fall back to a
  deterministic engine with the same response shapes; the UI labels which mode answered.
- **Privacy & cost.** No message text is persisted; an `interactions` table logs mode, tools and
  token usage. The gateway rate-limits AI endpoints at 20/min per client; both require login.

## Consequences
- + AI answers are grounded in live data and cannot exceed the user's permissions.
- + The product works with or without an API key; tests run with a fake client.
- − Latency of tool loops (seconds): gateway timeout for this service is 120 s.
- − Conversation state lives in the browser (stateless service); long chats are trimmed to 20 turns.
