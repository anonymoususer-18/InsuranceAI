"""Hybrid retrieval: BM25 + dense vectors, fused with Reciprocal Rank Fusion (RRF).

RRF ranks by sum(1 / (k + rank)) across retrievers, so it needs no score calibration between a
BM25 score and a cosine similarity. A relevance gate drops dense matches below `min_dense` so
off-topic questions return nothing instead of the "least bad" chunk.
"""

from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from app.rag.bm25 import BM25
from app.rag.chunking import Chunk, Document, chunk_document
from app.rag.embeddings import Embedder

Mode = Literal["hybrid", "bm25", "dense"]
RRF_K = 60
CANDIDATES = 25
# Weighted RRF. Tuned on eval/rag_eval.jsonl (python -m app.rag.eval): equal weights let noisy
# lexical matches outrank better semantic ones on paraphrased questions.
BM25_WEIGHT = 0.7
# Gate thresholds, measured on the eval set (see docs/rag.md). An exact keyword hit ("MWPA",
# "10(10D)") can have a modest embedding score, so strong lexical evidence lowers the bar; a weak
# lone keyword ("write" in "write to support") does not pass.
STRONG_BM25 = 6.0
LEXICAL_MIN_DENSE_DROP = 0.10


@dataclass
class Hit:
    index: int
    doc_id: str
    title: str
    category: str
    doc_type: str
    heading: str
    section: str
    text: str
    score: float
    matched_by: list[str] = field(default_factory=list)
    dense_score: float | None = None

    @property
    def source(self) -> str:
        """Stable id used as the `source` of a search_result block and in citations."""
        return f"kb://{self.doc_id}#{self.index}"


class KnowledgeIndex:
    def __init__(
        self,
        documents: list[Document],
        chunks: list[Chunk],
        embeddings: np.ndarray | None,
        embedder: Embedder | None,
        min_dense: float,
        bm25_weight: float = BM25_WEIGHT,
    ) -> None:
        self.documents = {d.doc_id: d for d in documents}
        self.chunks = chunks
        self.embedder = embedder
        self.embeddings = embeddings if embedder is not None else None
        self.min_dense = min_dense
        self.weights = {"bm25": bm25_weight, "dense": 1.0}
        self.bm25 = BM25([c.indexed_text for c in chunks])

    @classmethod
    def build(
        cls,
        documents: list[Document],
        embedder: Embedder | None,
        min_dense: float = 0.6,
        bm25_weight: float = BM25_WEIGHT,
    ) -> "KnowledgeIndex":
        chunks = [c for d in documents for c in chunk_document(d)]
        vectors = embedder.embed_documents([c.indexed_text for c in chunks]) if embedder else None
        return cls(documents, chunks, vectors, embedder, min_dense, bm25_weight)

    @property
    def retrieval(self) -> str:
        return "hybrid" if self.embeddings is not None else "lexical"

    @property
    def embedder_name(self) -> str | None:
        return self.embedder.name if self.embedder else None

    def _allowed(self, category: str | None) -> np.ndarray:
        if not category:
            return np.ones(len(self.chunks), dtype=bool)
        return np.array(
            [self.documents[c.doc_id].category in (category, "general") for c in self.chunks]
        )

    def _relevant(self, dense_score: float, bm25_score: float) -> bool:
        """Relevance gate applied to every hit when embeddings are available."""
        if dense_score >= self.min_dense:
            return True
        return bm25_score >= STRONG_BM25 and dense_score >= self.min_dense - LEXICAL_MIN_DENSE_DROP

    def search(
        self, query: str, k: int = 5, category: str | None = None, mode: Mode = "hybrid"
    ) -> list[Hit]:
        if not query.strip() or not self.chunks:
            return []
        allowed = self._allowed(category)
        rankings: dict[str, list[int]] = {}

        lexical = np.array(self.bm25.scores(query))
        if mode in ("hybrid", "bm25"):
            order = [i for i in np.argsort(-lexical) if allowed[i] and lexical[i] > 0]
            rankings["bm25"] = order[:CANDIDATES]

        dense = None
        if mode in ("hybrid", "dense") and self.embeddings is not None and self.embedder:
            dense = self.embeddings @ self.embedder.embed_query(query)
            order = [i for i in np.argsort(-dense) if allowed[i] and dense[i] >= self.min_dense]
            rankings["dense"] = order[:CANDIDATES]

        fused: dict[int, float] = {}
        matched: dict[int, list[str]] = {}
        for name, order in rankings.items():
            for rank, idx in enumerate(order):
                fused[idx] = fused.get(idx, 0.0) + self.weights[name] / (RRF_K + rank + 1)
                matched.setdefault(idx, []).append(name)

        ranked = sorted(fused, key=lambda i: -fused[i])
        if dense is not None:
            ranked = [i for i in ranked if self._relevant(float(dense[i]), float(lexical[i]))]
        best = ranked[:k]
        hits = []
        for idx in best:
            chunk = self.chunks[idx]
            doc = self.documents[chunk.doc_id]
            hits.append(
                Hit(
                    index=idx,
                    doc_id=doc.doc_id,
                    title=doc.title,
                    category=doc.category,
                    doc_type=doc.doc_type,
                    heading=chunk.heading,
                    section=chunk.section,
                    text=chunk.text,
                    score=round(fused[idx], 5),
                    matched_by=matched[idx],
                    dense_score=round(float(dense[idx]), 4) if dense is not None else None,
                )
            )
        return hits
