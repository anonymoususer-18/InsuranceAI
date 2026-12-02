# API contracts

All public routes are reached through the gateway at `http://localhost:8080`. Every service also
serves interactive OpenAPI docs at `http://127.0.0.1:<port>/docs` when running locally.
Errors are JSON `{"detail": "<stable_code>"}`; validation errors are
`{"detail": "validation_error", "errors": [{loc, msg, type}]}`.

Auth: `Authorization: Bearer <JWT>` from `/api/auth/login` or `/api/auth/register`.
🔓 = public, 🔑 = any logged-in user (ownership enforced), 🛡 = admin, 🔒 = internal token.

## auth-service — `/api/auth`
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/register` | 🔓 | `{email, password, full_name, phone?}` → 201 `{access_token, expires_in, user}`; 409 `email_already_registered` |
| POST | `/login` | 🔓 | `{email, password}` → token; 401 `invalid_credentials` (same for unknown email) |
| GET | `/me` | 🔑 | current user |

## catalog-service — `/api/catalog`
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/categories` | 🔓 | 4 categories with active `plan_count` |
| GET | `/insurers` | 🔓 | |
| GET | `/plans?category=&insurer_id=&q=&include_inactive=` | 🔓 | plans with embedded insurer |
| GET | `/plans/{id}` | 🔓 | |
| POST | `/plans` | 🛡 | create plan; 422 `unknown_insurer` |
| PATCH | `/plans/{id}` | 🛡 | `{base_rate?, is_active?, features?}` |

## quote-service — `/api/quotes`
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `` | 🔓 (owner set if token sent) | `{category, details}` discriminated by category → offers sorted by `total_premium` + `ineligible[]` |
| GET | `` | 🔑 | my last 20 quotes (summary) |
| GET | `/{id}` | 🔓/🔑 | anonymous quotes by id; owned quotes owner/admin only (404 otherwise) |

`details` per category:
- health `{member_ages[1..6], sum_insured, city_tier 1-3, smoker, pre_existing_conditions}`
- life `{age 18-70, cover_amount, term_years 5-40, annual_income, smoker}` (age+term ≤ 85)
- motor `{registration_number, vehicle_value, vehicle_age_years, engine_cc, ncb_percent, zero_depreciation, city_tier}`
- travel `{destination asia|europe|usa_canada|worldwide, trip_days 1-180, traveller_ages[], sum_insured}`

## policy-service — `/api/policies`
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `` | 🔑 | `{quote_id, offer_id, insured{full_name, date_of_birth, email, phone, nominee_name?, nominee_relation?}}` — no price fields (422 if sent). 201 PENDING_PAYMENT; 200 if same offer already pending. 404 `quote_not_found`, 409 `quote_expired`, 422 `offer_not_in_quote`, `nominee_required_for_life` |
| GET | `?all_users=` | 🔑 (🛡 for all) | |
| GET | `/{id}` | 🔑 | owner/admin |
| POST | `/{id}/cancel` | 🔑 | pending, or active within 15-day free look; 409 `free_look_period_over` / `invalid_status_transition` |
| POST | `/internal/policies/{id}/activate` | 🔒 | `{payment_id}`; idempotent per payment; **blocked at gateway** |

Fields consumed by other services: `id, owner_id, status, category, premium, cover_amount,
policy_number, start_date, end_date`.

## payment-service — `/api/payments`
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `` | 🔑 | `{policy_id}` → amount from policy; 409 `policy_not_payable` |
| POST | `/{id}/confirm` | 🔑 | `{method: card|upi|netbanking, instrument_token}`; SUCCESS/FAILED; 422 `raw_card_data_not_accepted`, `invalid_instrument`; 409 `amount_mismatch`; idempotent on SUCCESS |
| POST | `/{id}/sync` | 🔑 | retry policy activation after a captured payment |
| GET | `` / `/{id}` | 🔑 | owner/admin |

Demo instruments: `tok_visa_success`, `tok_visa_fail`, `<name>@<bank>` UPI ids (contains `fail`/`decline` → declined), `bank_<code>`.

## claims-service — `/api/claims`
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/types` | 🔑 | claim types per category |
| POST | `` | 🔑 | `{policy_id, claim_type, incident_date, amount, description}`; 409 `policy_not_active`, `exceeds_remaining_cover`, `duplicate_claim`; 422 `claim_type_not_valid_for_policy`, `incident_in_future`, `incident_outside_coverage` |
| GET | `?all_users=&status=` | 🔑 (🛡 for all) | |
| GET | `/{id}` | 🔑 | owner/admin |
| POST | `/{id}/withdraw` | 🔑 owner | only while SUBMITTED |
| POST | `/{id}/transition` | 🛡 | `{status, note?, approved_amount?}`; approve needs amount ≤ claimed; reject needs note |

## gateway
| Path | Notes |
|---|---|
| `GET /health` | gateway liveness |
| `GET /api/health` | aggregated health of all six services (503 if any is down) |
| anything containing `/internal`, `..` or `\` | 404 |

## advisor-service — `/api/advisor` (AI)
| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/status` | 🔓 | `{mode: "ai"|"offline", model, features}` |
| POST | `/chat` | 🔑 | `{message ≤2000, history: [{role: user|assistant, content}] ≤40}` → `{reply, mode, quotes: [{quote_id, category, offer_count, best_premium, best_plan}], tools_used, fallback_reason?}` |
| POST | `/recommend` | 🔑 | `{quote_id, needs? ≤500}` → `{summary, picks: [{offer_id, rank, headline, why[], watch_out[], plan_name, insurer_name, total_premium}], questions_to_consider[], mode, fallback_reason?}`; 404 `quote_not_found` |
| GET | `/usage` | 🛡 | calls and token usage grouped by kind and mode |
| POST | `/ask` | 🔑 | RAG Q&A `{question 3-500, category?}` → `{answer, found, mode, sources: [{n, doc_id, title, section, heading, snippet}], fallback_reason?}` |
| GET | `/kb/search?q=&category=&k=` | 🔓 | ranked passages (no LLM) with `score`, `matched_by` (bm25/dense) |
| GET | `/kb/stats` | 🔓 | `{documents, chunks, retrieval: hybrid|lexical, embedder, titles}` |

Chat tools available to the model (all read-only, user's JWT): `search_knowledge_base` (returns `search_result` blocks), `search_plans`, `quote_health`,
`quote_life`, `quote_motor`, `quote_travel`, `get_my_policies`, `get_my_claims`.
`fallback_reason` values: `not_configured`, `auth`, `permission`, `rate_limited`, `timeout`,
`connection`, `api_<status>`, `refusal`, `max_tokens`, `bad_output`, `no_valid_picks`.
