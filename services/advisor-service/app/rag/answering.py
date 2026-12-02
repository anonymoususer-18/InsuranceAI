"""Turn retrieved chunks into model input (search_result blocks) and answers with citations."""

import re
from typing import Any

from app.rag.bm25 import tokenize
from app.rag.index import Hit

SNIPPET_CHARS = 280
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z₹0-9])")


def search_result_blocks(hits: list[Hit]) -> list[dict[str, Any]]:
    """Anthropic `search_result` content blocks: Claude cites them natively."""
    return [
        {
            "type": "search_result",
            "source": h.source,
            "title": h.heading,
            "content": [{"type": "text", "text": h.text}],
            "citations": {"enabled": True},
        }
        for h in hits
    ]


def snippet(text: str, limit: int = SNIPPET_CHARS) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rsplit(" ", 1)[0] + "…"


def source_view(n: int, hit: Hit) -> dict[str, Any]:
    return {
        "n": n,
        "doc_id": hit.doc_id,
        "title": hit.title,
        "section": hit.section,
        "heading": hit.heading,
        "snippet": snippet(hit.text),
    }


def extractive_answer(
    question: str, hits: list[Hit], max_sentences: int = 3, idf: dict[str, float] | None = None
) -> str:
    """Offline answer: the sentences from the top passages that best match the question.

    Overlap is IDF-weighted when `idf` is given, so a rare decisive term ("80D", "MWPA") outweighs
    common ones ("tax", "insurance"); passages lower in the ranking get a small penalty.
    """
    terms = set(tokenize(question))
    weight = idf or {}
    candidates: list[tuple[float, int, int, str]] = []
    for h_rank, hit in enumerate(hits[:3]):
        body = " ".join(line.lstrip("- ").strip() for line in hit.text.splitlines())
        for s_pos, sentence in enumerate(_SENTENCE.split(body)):
            overlap = terms & set(tokenize(sentence))
            if overlap:
                score = sum(weight.get(t, 1.0) for t in overlap) * (1 - 0.15 * h_rank)
                # keep (hit rank, position) so the final answer reads in document order
                candidates.append((score, h_rank, s_pos, sentence.strip()))
    if not candidates:
        return snippet(hits[0].text, 400)
    best = sorted(candidates, key=lambda c: -c[0])[:max_sentences]
    best.sort(key=lambda c: (c[1], c[2]))  # keep reading order
    return " ".join(c[3] for c in best)
