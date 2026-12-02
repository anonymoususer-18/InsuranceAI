# advisor-service (port 8007, prefix /api/advisor)

The AI layer: a chat assistant ("Hub") and plan recommendations, powered by Claude via the
Anthropic Python SDK, with a deterministic offline engine when Claude is unavailable.

- `app/llm.py` — the only module that calls Claude. Model `claude-opus-5-5` (env `AI_MODEL`),
  adaptive thinking, explicit effort (`CHAT_EFFORT=low`, `RECOMMEND_EFFORT=medium`), prompt
  caching, server-side refusal fallbacks (`fallbacks="default"`). Do not set `temperature` or a
  forced `tool_choice` (both rejected by this model). Every SDK error → `AIUnavailableError(reason)`.
- Chat is a tool loop we host (`ClaudeAdvisor.chat`), bounded by `CHAT_MAX_TOOL_ROUNDS`. Tools in
  `app/tools.py` are **read-only** (quotes are free and non-binding) and run with the end user's
  JWT, so the model can only see what the user can see. Never add a tool that buys, pays,
  cancels or approves anything.
- Recommend is a workflow, not an agent: we fetch the priced quote ourselves, then one Claude call
  with a JSON-schema structured output. `_materialise` drops any pick whose `offer_id` is not in
  the quote (hallucination guard) and takes plan/price from our data, never from model text.
- `app/fallback.py` must keep producing the same response shapes as the AI path.
- `Interaction` rows log metadata + token usage only — never message text (privacy).
- Prompts in `app/prompts.py` stay byte-stable (no timestamps/user data) to keep the cache warm.
- Tests never hit the network: `tests/conftest.py` strips Anthropic credentials and provides
  `FakeAnthropic` (scripted responses) and `FakeBackend`.

Config: `ANTHROPIC_API_KEY` (or any SDK credential) enables AI mode; `AI_ENABLED=false` forces
offline mode. `GET /api/advisor/status` reports which mode is live; `GET /api/advisor/usage`
(admin) reports calls and tokens.

## RAG (knowledge base) — see docs/rag.md

- Corpus: `knowledge/*.md` with front matter (`title`, `category`, `doc_type`). Fictional plans only;
  keep plan names identical to catalog-service seed data.
- `app/rag/` is config-free (no FastAPI/settings imports) so the eval CLI and tests can use it alone.
- Retrieval: BM25 + bge-small embeddings, weighted RRF (`BM25_WEIGHT`), relevance gate
  (`min_dense`, `STRONG_BM25`). These constants were tuned on `eval/rag_eval.jsonl`; change them
  only with a before/after eval run (`python -m app.rag.eval`).
- Passages reach Claude as `search_result` blocks; citations come back as
  `search_result_location` and are numbered by `render_cited`. Never send `citations` arrays inside
  user messages (rejected by API version 2026-10-21).
- Tests use `RAG_EMBEDDER=hash` (gate 0.20); the real model is only used by the eval stage.
