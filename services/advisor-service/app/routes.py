import time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clients import Backend, BackendError, get_backend
from app.config import Settings, get_settings
from app.db import get_db
from app.fallback import chat_offline, recommend_offline
from app.knowledge import get_knowledge
from app.llm import AIUnavailableError, ClaudeAdvisor, Usage, credentials_configured
from app.models import Interaction
from app.rag.answering import extractive_answer, source_view
from app.rag.index import Hit, KnowledgeIndex
from app.schemas import (
    AskRequest,
    AskResponse,
    ChatRequest,
    ChatResponse,
    KbHit,
    KbSearchResponse,
    KbStats,
    RecommendRequest,
    RecommendResponse,
    Source,
    StatusResponse,
    UsageRow,
)
from app.tools import ToolExecutor
from insurehub_common.auth import CurrentUser, get_current_user, require_admin

router = APIRouter(prefix="/api/advisor", tags=["advisor"])

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(get_current_user)]
BackendDep = Annotated[Backend, Depends(get_backend)]

_advisor: ClaudeAdvisor | None = None


def get_advisor() -> ClaudeAdvisor | None:
    """The Claude client, or None when AI is disabled or no credentials are configured."""
    global _advisor
    settings = get_settings()
    if not settings.ai_enabled or not credentials_configured(settings):
        return None
    if _advisor is None:
        _advisor = ClaudeAdvisor.from_settings(settings)
    return _advisor


AdvisorDep = Annotated[ClaudeAdvisor | None, Depends(get_advisor)]
KbDep = Annotated[KnowledgeIndex, Depends(get_knowledge)]
NOT_FOUND_ANSWER = (
    "I couldn't find that in InsureHub's documents. Try rephrasing, or ask about cover, waiting "
    "periods, exclusions, claims, tax benefits or InsureHub's rules."
)


def _sources(cited: list[str], passages: dict[str, Hit]) -> list[Source]:
    return [Source(**source_view(n, passages[s])) for n, s in enumerate(cited, 1) if s in passages]


def _log(db: Session, user: CurrentUser, kind: str, mode: str, started: float, *,
         model: str | None = None, usage: Usage | None = None, tools: list[str] | None = None,
         reason: str | None = None) -> None:  # fmt: skip
    usage = usage or Usage()
    db.add(
        Interaction(
            owner_id=user.id,
            kind=kind,
            mode=mode,
            model=model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            tools_used=tools or [],
            fallback_reason=reason,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    )
    db.commit()


@router.get("/status", response_model=StatusResponse)
def advisor_status(advisor: AdvisorDep) -> StatusResponse:
    return StatusResponse(
        mode="ai" if advisor else "offline",
        model=advisor.model if advisor else None,
        features=["chat", "recommend", "ask"],
    )


@router.post("/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    db: DbDep,
    user: UserDep,
    backend: BackendDep,
    advisor: AdvisorDep,
    kb: KbDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatResponse:
    started = time.perf_counter()
    limit = settings.chat_max_message_chars
    history = [
        {"role": t.role, "content": t.content[:limit]}
        for t in body.history[-settings.chat_max_history :]
    ]
    while history and history[0]["role"] != "user":  # API requires a user turn first
        history.pop(0)

    def new_tools() -> ToolExecutor:
        return ToolExecutor(backend, user, kb=kb, top_k=settings.rag_top_k)

    tools = new_tools()
    reason = None if advisor else "not_configured"
    if advisor:
        try:
            result = advisor.chat(history, body.message, tools)
            _log(db, user, "chat", "ai", started, model=advisor.model, usage=result.usage,
                 tools=tools.used)  # fmt: skip
            return ChatResponse(reply=result.reply, mode="ai", quotes=tools.quotes,
                                tools_used=tools.used,
                                sources=_sources(result.cited, tools.passages))  # fmt: skip
        except AIUnavailableError as exc:
            reason = exc.reason
            tools = new_tools()  # discard partial AI tool trace

    reply, cited = chat_offline(body.message, tools)
    _log(db, user, "chat", "offline", started, tools=tools.used, reason=reason)
    return ChatResponse(reply=reply, mode="offline", quotes=tools.quotes, tools_used=tools.used,
                        fallback_reason=reason,
                        sources=_sources(cited, tools.passages))  # fmt: skip


# ---------------------------------------------------------------- RAG: knowledge base


@router.post("/ask", response_model=AskResponse)
def ask(
    body: AskRequest,
    db: DbDep,
    user: UserDep,
    advisor: AdvisorDep,
    kb: KbDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AskResponse:
    """Retrieval-augmented Q&A: hybrid search, then a cited answer grounded in the passages."""
    started = time.perf_counter()
    hits = kb.search(body.question, k=settings.rag_top_k, category=body.category)
    passages = {h.source: h for h in hits}
    if not hits:
        _log(db, user, "ask", "ai" if advisor else "offline", started, reason="no_passages")
        return AskResponse(answer=NOT_FOUND_ANSWER, mode="ai" if advisor else "offline",
                           found=False, sources=[])  # fmt: skip

    reason = None if advisor else "not_configured"
    if advisor:
        try:
            result = advisor.ask(body.question, hits)
            _log(db, user, "ask", "ai", started, model=advisor.model, usage=result.usage)
            return AskResponse(answer=result.answer, mode="ai", found=True,
                               sources=_sources(result.cited, passages))  # fmt: skip
        except AIUnavailableError as exc:
            reason = exc.reason

    _log(db, user, "ask", "offline", started, reason=reason)
    return AskResponse(
        answer=extractive_answer(body.question, hits, idf=kb.bm25.idf),
        mode="offline",
        found=True,
        sources=_sources([h.source for h in hits[:3]], passages),
        fallback_reason=reason,
    )


@router.get("/kb/search", response_model=KbSearchResponse)
def kb_search(
    kb: KbDep,
    q: Annotated[str, Query(min_length=2, max_length=200)],
    category: Literal["health", "life", "motor", "travel"] | None = None,
    k: Annotated[int, Query(ge=1, le=10)] = 5,
) -> KbSearchResponse:
    """Public retrieval-only search (no LLM): powers the Help Centre results list."""
    hits = kb.search(q, k=k, category=category)
    return KbSearchResponse(
        query=q,
        retrieval=kb.retrieval,
        results=[
            KbHit(**source_view(n, h), score=h.score, matched_by=h.matched_by, category=h.category)
            for n, h in enumerate(hits, 1)
        ],
    )


@router.get("/kb/stats", response_model=KbStats)
def kb_stats(kb: KbDep) -> KbStats:
    return KbStats(
        documents=len(kb.documents),
        chunks=len(kb.chunks),
        retrieval=kb.retrieval,
        embedder=kb.embedder_name,
        titles=sorted(d.title for d in kb.documents.values()),
    )


def _materialise(data: dict[str, Any], quote: dict[str, Any]) -> list[dict[str, Any]]:
    """Keep only picks that reference real offers (guards against hallucinated ids)."""
    offers = {o["id"]: o for o in quote["offers"]}
    picks, seen = [], set()
    for p in data.get("picks", []):
        offer = offers.get(p.get("offer_id"))
        if offer is None or offer["id"] in seen:
            continue
        seen.add(offer["id"])
        picks.append(
            {
                **p,
                "rank": len(picks) + 1,
                "plan_name": offer["plan_name"],
                "insurer_name": offer["insurer"]["name"],
                "total_premium": offer["total_premium"],
            }
        )
    return picks[:3]


@router.post("/recommend", response_model=RecommendResponse)
def recommend(
    body: RecommendRequest, db: DbDep, user: UserDep, backend: BackendDep, advisor: AdvisorDep
) -> RecommendResponse:
    started = time.perf_counter()
    try:
        quote = backend.get_quote(body.quote_id, user.token)
    except BackendError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "quote_not_found") from exc

    needs = body.needs.strip()
    reason = None if advisor else "not_configured"
    if advisor and quote["offers"]:
        payload = {
            "category": quote["category"],
            "customer_profile": quote["details"],
            "what_matters_to_customer": needs or "(nothing specific stated)",
            "offers": [
                {
                    "offer_id": o["id"],
                    "plan": o["plan_name"],
                    "insurer": o["insurer"]["name"],
                    "total_premium_inr": o["total_premium"],
                    "cover_inr": o["cover_amount"],
                    "claim_settlement_ratio": o["insurer"]["claim_settlement_ratio"],
                    "insurer_rating": o["insurer"]["rating"],
                    "network_hospitals": o.get("network_hospitals"),
                    "features": o.get("features", []),
                }
                for o in quote["offers"]
            ],
            "not_eligible": [f"{i['plan_name']}: {i['reason']}" for i in quote["ineligible"]],
        }
        try:
            result = advisor.recommend(payload)
            picks = _materialise(result.data, quote)
            if picks:
                _log(db, user, "recommend", "ai", started, model=advisor.model,
                     usage=result.usage)  # fmt: skip
                return RecommendResponse(
                    quote_id=quote["id"],
                    mode="ai",
                    summary=result.data.get("summary", ""),
                    picks=picks,
                    questions_to_consider=result.data.get("questions_to_consider", [])[:3],
                )
            reason = "no_valid_picks"
        except AIUnavailableError as exc:
            reason = exc.reason

    data = recommend_offline(quote, needs)
    _log(db, user, "recommend", "offline", started, reason=reason)
    return RecommendResponse(
        quote_id=quote["id"],
        mode="offline",
        summary=data["summary"],
        picks=_materialise(data, quote),
        questions_to_consider=data["questions_to_consider"],
        fallback_reason=reason,
    )


@router.get("/usage", response_model=list[UsageRow])
def usage_report(db: DbDep, _: Annotated[CurrentUser, Depends(require_admin)]) -> list[UsageRow]:
    rows = db.execute(
        select(
            Interaction.kind,
            Interaction.mode,
            func.count(),
            func.sum(Interaction.input_tokens),
            func.sum(Interaction.output_tokens),
            func.sum(Interaction.cache_read_tokens),
        ).group_by(Interaction.kind, Interaction.mode)
    ).all()
    return [
        UsageRow(
            kind=k,
            mode=m,
            calls=c,
            input_tokens=i or 0,
            output_tokens=o or 0,
            cache_read_tokens=r or 0,
        )
        for k, m, c, i, o, r in rows
    ]
