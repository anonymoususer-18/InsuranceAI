"""Service wiring for the RAG knowledge base: ingest at startup, expose the index to routes."""

import logging
import time
from pathlib import Path

from app.config import Settings
from app.db import SessionLocal
from app.rag.chunking import load_corpus
from app.rag.embeddings import make_embedder
from app.rag.index import KnowledgeIndex
from app.rag.store import load_index, sync_corpus

logger = logging.getLogger("insurehub")

_index: KnowledgeIndex | None = None


def init_knowledge(settings: Settings) -> KnowledgeIndex:
    """Sync the markdown corpus into the database (incremental) and load the search index."""
    global _index
    started = time.perf_counter()
    documents = load_corpus(Path(settings.rag_corpus_dir))
    embedder = make_embedder(settings.rag_embedder, settings.rag_model, settings.rag_model_cache)
    with SessionLocal() as db:
        stats = sync_corpus(db, documents, embedder)
        _index = load_index(db, documents, embedder, settings.rag_min_dense)
    logger.info(
        "knowledge_base_ready",
        extra={
            "extra_fields": {
                "documents": len(documents),
                "chunks": len(_index.chunks),
                "retrieval": _index.retrieval,
                "embedder": _index.embedder_name,
                "added": stats.added,
                "updated": stats.updated,
                "unchanged": stats.unchanged,
                "removed": stats.removed,
                "ms": int((time.perf_counter() - started) * 1000),
            }
        },
    )
    return _index


def get_knowledge() -> KnowledgeIndex:
    if _index is None:
        raise RuntimeError("knowledge base not initialised")
    return _index
