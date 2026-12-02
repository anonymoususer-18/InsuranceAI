from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field

from insurehub_common.settings import CommonSettings

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(CommonSettings):
    database_url: str = "sqlite:///./data/advisor.db"

    catalog_service_url: str = "http://localhost:8002"
    quote_service_url: str = "http://localhost:8003"
    policy_service_url: str = "http://localhost:8004"
    claims_service_url: str = "http://localhost:8006"

    # Claude. The SDK reads ANTHROPIC_API_KEY (or another configured credential) itself;
    # when none is available the service runs its offline engine instead.
    anthropic_api_key: str | None = Field(default=None, repr=False)
    ai_enabled: bool = True
    ai_model: str = "claude-opus-5-5"
    chat_effort: Effort = "low"  # conversational turns: fast and cheap
    recommend_effort: Effort = "medium"  # ranking + explanation needs a bit more judgement
    chat_max_tool_rounds: int = Field(default=6, ge=1, le=12)
    ai_timeout_seconds: float = Field(default=60.0, gt=0, le=600)

    # RAG knowledge base (see docs/rag.md). Embeddings run locally - no API key needed.
    rag_embedder: Literal["fastembed", "hash", "none"] = "fastembed"
    rag_model: str = "BAAI/bge-small-en-v1.5"
    rag_model_cache: str = "./data/models"
    rag_corpus_dir: str = str(Path(__file__).resolve().parent.parent / "knowledge")
    rag_top_k: int = Field(default=5, ge=1, le=10)
    rag_min_dense: float = Field(default=0.6, ge=0, le=1)

    chat_max_history: int = Field(default=20, ge=2, le=50)
    chat_max_message_chars: int = Field(default=2000, ge=100, le=8000)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # secrets come from the environment
