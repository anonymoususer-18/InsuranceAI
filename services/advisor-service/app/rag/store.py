"""Persist the knowledge base (documents, chunks, embedding vectors) in the service database.

Ingestion is incremental: a document is re-chunked and re-embedded only when its content hash or
the embedding model changes; documents deleted from the corpus are removed from the index.
"""

from dataclasses import dataclass

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import KbChunk, KbDocument
from app.rag.chunking import Chunk, Document, chunk_document
from app.rag.embeddings import Embedder
from app.rag.index import KnowledgeIndex
from insurehub_common.utils import utcnow


@dataclass
class SyncStats:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    chunks_embedded: int = 0


def sync_corpus(db: Session, documents: list[Document], embedder: Embedder | None) -> SyncStats:
    stats = SyncStats()
    model = embedder.name if embedder else "none"
    on_disk = {d.doc_id for d in documents}
    for stale in db.scalars(select(KbDocument).where(KbDocument.id.not_in(on_disk))):
        db.execute(delete(KbChunk).where(KbChunk.doc_id == stale.id))
        db.delete(stale)
        stats.removed += 1

    for doc in documents:
        row = db.get(KbDocument, doc.doc_id)
        if row and row.content_hash == doc.content_hash and row.embedder == model:
            stats.unchanged += 1
            continue
        chunks = chunk_document(doc)
        vectors = embedder.embed_documents([c.indexed_text for c in chunks]) if embedder else None
        db.execute(delete(KbChunk).where(KbChunk.doc_id == doc.doc_id))
        if row is None:
            row = KbDocument(id=doc.doc_id)
            db.add(row)
            stats.added += 1
        else:
            stats.updated += 1
        row.title, row.category, row.doc_type = doc.title, doc.category, doc.doc_type
        row.content_hash, row.embedder = doc.content_hash, model
        row.chunk_count, row.indexed_at = len(chunks), utcnow()
        for i, chunk in enumerate(chunks):
            db.add(
                KbChunk(
                    doc_id=doc.doc_id,
                    ordinal=chunk.ordinal,
                    heading=chunk.heading,
                    section=chunk.section,
                    text=chunk.text,
                    embedding=vectors[i].astype(np.float32).tobytes()
                    if vectors is not None
                    else None,
                )
            )
        stats.chunks_embedded += len(chunks) if vectors is not None else 0
    db.commit()
    return stats


def load_index(
    db: Session, documents: list[Document], embedder: Embedder | None, min_dense: float
) -> KnowledgeIndex:
    """Rebuild the in-memory search index from the stored chunks and vectors."""
    rows = list(db.scalars(select(KbChunk).order_by(KbChunk.doc_id, KbChunk.ordinal)))
    chunks = [Chunk(r.doc_id, r.ordinal, r.heading, r.section, r.text) for r in rows]
    vectors = None
    if embedder is not None and rows and all(r.embedding for r in rows):
        vectors = np.stack([np.frombuffer(r.embedding, dtype=np.float32) for r in rows])
    return KnowledgeIndex(documents, chunks, vectors, embedder, min_dense)
