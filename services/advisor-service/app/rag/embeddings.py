"""Text embedding backends.

- FastEmbedEmbedder: BAAI/bge-small-en-v1.5 (384-d) run locally through ONNX Runtime via
  `fastembed`. No API key, no data leaves the machine; the model (~130 MB) is downloaded once
  into the cache dir (baked into the Docker image).
- HashingEmbedder: deterministic feature-hashing bag-of-words. Used in unit tests and as an
  always-available fallback; it is NOT semantic, so evaluations report it separately.
"""

import hashlib
import logging
from typing import Protocol

import numpy as np

from app.rag.bm25 import tokenize

logger = logging.getLogger("insurehub")


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def _normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=-1, keepdims=True)
    return (matrix / np.where(norms == 0, 1, norms)).astype(np.float32)


class HashingEmbedder:
    def __init__(self, dim: int = 512) -> None:
        self.dim = dim
        self.name = f"hashing-{dim}"

    def _vector(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        for token in tokenize(text):
            h = int.from_bytes(hashlib.blake2b(token.encode(), digest_size=8).digest(), "big")
            vec[h % self.dim] += 1.0 if (h >> 32) & 1 else -1.0
        return vec

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return _normalise(np.stack([self._vector(t) for t in texts]))

    def embed_query(self, text: str) -> np.ndarray:
        return _normalise(self._vector(text)[None, :])[0]


class FastEmbedEmbedder:
    def __init__(self, model_name: str, cache_dir: str) -> None:
        from fastembed import TextEmbedding  # heavy import, only when actually used

        self.name = model_name
        self._model = TextEmbedding(model_name, cache_dir=cache_dir)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return _normalise(np.stack(list(self._model.embed(texts))))

    def embed_query(self, text: str) -> np.ndarray:
        # bge models use an instruction prefix for queries; fastembed applies it in query_embed
        return _normalise(np.stack(list(self._model.query_embed([text]))))[0]


def make_embedder(kind: str, model_name: str, cache_dir: str) -> Embedder | None:
    """Return the requested embedder, or None (lexical-only retrieval) if it cannot load."""
    if kind == "none":
        return None
    if kind == "hash":
        return HashingEmbedder()
    try:
        return FastEmbedEmbedder(model_name, cache_dir)
    except Exception as exc:  # missing package, no network for first download, bad model
        logger.warning(
            "embedder_unavailable",
            extra={"extra_fields": {"model": model_name, "error": type(exc).__name__}},
        )
        return None
