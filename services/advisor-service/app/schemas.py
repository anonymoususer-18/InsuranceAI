from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Mode = Literal["ai", "offline"]


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=40)


class QuoteCard(BaseModel):
    quote_id: str
    category: str
    offer_count: int
    best_premium: float | None
    best_plan: str | None


class ChatResponse(BaseModel):
    reply: str
    mode: Mode
    quotes: list[QuoteCard]
    tools_used: list[str]
    fallback_reason: str | None = None
    sources: list["Source"] = Field(default_factory=list)  # knowledge-base passages cited


class RecommendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote_id: str = Field(min_length=1, max_length=36)
    needs: str = Field(default="", max_length=500)


class Pick(BaseModel):
    offer_id: str
    rank: int
    headline: str
    why: list[str]
    watch_out: list[str]
    plan_name: str
    insurer_name: str
    total_premium: float


class RecommendResponse(BaseModel):
    quote_id: str
    mode: Mode
    summary: str
    picks: list[Pick]
    questions_to_consider: list[str]
    fallback_reason: str | None = None


class StatusResponse(BaseModel):
    mode: Mode
    model: str | None
    features: list[str]


class UsageRow(BaseModel):
    kind: str
    mode: str
    calls: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int


# ---------------------------------------------------------------- RAG


class Source(BaseModel):
    n: int
    doc_id: str
    title: str
    section: str
    heading: str
    snippet: str


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=500)
    category: Literal["health", "life", "motor", "travel"] | None = None


class AskResponse(BaseModel):
    answer: str
    mode: Mode
    found: bool
    sources: list[Source]
    fallback_reason: str | None = None


class KbHit(Source):
    score: float
    matched_by: list[str]
    category: str


class KbSearchResponse(BaseModel):
    query: str
    retrieval: str
    results: list[KbHit]


class KbStats(BaseModel):
    documents: int
    chunks: int
    retrieval: str
    embedder: str | None
    titles: list[str]


ChatResponse.model_rebuild()
