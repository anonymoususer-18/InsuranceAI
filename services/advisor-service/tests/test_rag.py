"""RAG: chunking, BM25, hybrid retrieval + relevance gate, ingestion, citations, endpoints."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from app.db import Base, SessionLocal, engine
from app.llm import render_cited
from app.models import KbChunk, KbDocument
from app.rag.answering import extractive_answer, search_result_blocks, snippet
from app.rag.bm25 import BM25, stem, tokenize
from app.rag.chunking import Document, chunk_document, load_corpus, parse_heading
from app.rag.embeddings import HashingEmbedder
from app.rag.eval import evaluate, load_set
from app.rag.index import KnowledgeIndex
from app.rag.store import load_index, sync_corpus
from tests.conftest import (
    KB,
    KNOWLEDGE_DIR,
    auth,
    make_advisor,
    response,
    text_block,
    tool_block,
    use_advisor,
)


def cited_block(text, *sources):
    citations = [
        SimpleNamespace(type="search_result_location", source=s, title="t", cited_text="c")
        for s in sources
    ]
    return SimpleNamespace(type="text", text=text, citations=citations)


def doc(body, doc_id="d1", category="health"):
    return Document(doc_id, "Guide", category, "guide", body, "hash")


# ---------------------------------------------------------------- chunking


def test_chunks_follow_headings_and_carry_context():
    body = (
        "# Guide\n\nIntro text.\n\n## Plan A\n\n### Waiting periods\n\n30 days."
        "\n\n## Plan B\n\nB text."
    )
    chunks = chunk_document(doc(body))
    assert [c.heading for c in chunks] == [
        "Guide",
        "Guide > Plan A > Waiting periods",
        "Guide > Plan B",
    ]
    assert chunks[1].section == "Waiting periods"
    assert chunks[1].indexed_text.startswith("Guide > Plan A > Waiting periods\n30 days.")


def test_long_sections_split_on_paragraphs():
    paras = "\n\n".join(f"Paragraph {i} " + "word " * 60 for i in range(6))
    chunks = chunk_document(doc(f"## Long\n\n{paras}"))
    assert len(chunks) > 1
    assert all(len(c.text) <= 1100 for c in chunks)
    assert all(c.heading == "Guide > Long" for c in chunks)


def test_corpus_front_matter_is_parsed():
    docs = {d.doc_id: d for d in load_corpus(KNOWLEDGE_DIR)}
    assert len(docs) >= 12
    assert docs["health-plan-wordings"].category == "health"
    assert docs["tax-benefits"].doc_type == "guide"
    assert all(len(d.content_hash) == 64 for d in docs.values())


# ---------------------------------------------------------------- BM25


def test_tokenize_stems_and_drops_stopwords():
    assert tokenize("The claims are covered") == ["claim", "cover"]
    assert stem("policies") == "policy"
    assert stem("bus") == "bus"  # too short to stem


def test_bm25_prefers_rare_matching_terms():
    bm = BM25(["waiting period for illness", "room rent limit", "waiting room"])
    scores = bm.scores("room rent")
    assert scores.index(max(scores)) == 1
    assert bm.scores("nothing matches") == [0.0, 0.0, 0.0]


# ---------------------------------------------------------------- retrieval


@pytest.mark.parametrize(
    ("question", "doc_id", "section"),
    [
        ("Lotus Complete Care pre-existing disease waiting period", "health-plan-wordings",
         "Waiting periods"),
        ("section 80D deduction parents", "tax-benefits", "Section 80D: health insurance"),
        ("MWPA", "term-insurance-guide", "Nominee and MWPA"),
        ("Schengen visa minimum cover", "travel-insurance-guide", "Schengen visa requirement"),
    ],
)  # fmt: skip
def test_hybrid_search_finds_the_right_section(question, doc_id, section):
    top = KB.search(question, k=3)[0]
    assert top.doc_id == doc_id
    assert top.section == section
    assert "bm25" in top.matched_by


def test_category_filter_keeps_general_docs():
    hits = KB.search("documents needed for a claim", k=10, category="motor")
    assert hits
    assert {h.category for h in hits} <= {"motor", "general"}


def test_off_topic_queries_return_nothing():
    assert KB.search("who won the cricket world cup") == []
    assert KB.search("   ") == []


def test_gate_requires_meaning_not_just_a_keyword():
    class OneDim:
        name = "fake"

        def embed_documents(self, texts):
            return np.ones((len(texts), 1), dtype=np.float32)

        def embed_query(self, text):
            return np.array([0.3], dtype=np.float32)  # weak semantic match everywhere

    docs = [doc("## A\n\nwrite to the support team"), doc("## B\n\nzero depreciation cover", "d2")]
    index = KnowledgeIndex.build(docs, OneDim(), min_dense=0.6)
    assert index.search("write me a function") == []  # weak keyword + weak meaning: dropped
    assert index._relevant(0.55, 7.0)  # strong keyword + moderate meaning: kept
    assert not index._relevant(0.45, 7.0)
    assert index._relevant(0.61, 0.0)


def test_lexical_only_mode_without_embedder():
    index = KnowledgeIndex.build(load_corpus(KNOWLEDGE_DIR), None)
    assert index.retrieval == "lexical"
    assert index.search("IDV depreciation", k=1)[0].section == "IDV"
    assert index.search("IDV", mode="dense") == []


def test_retrieval_quality_floor_on_eval_set():
    """Guards against regressions; the real-model numbers are in docs/rag.md."""
    cases = load_set(KNOWLEDGE_DIR.parent / "eval" / "rag_eval.jsonl")
    result = evaluate(KB, cases, "hybrid")
    assert len(cases) >= 40
    assert result["hit@5"] >= 0.8
    assert result["mrr"] >= 0.6


# ---------------------------------------------------------------- persistence


def test_sync_is_incremental_and_index_reloads():
    Base.metadata.create_all(engine)  # self-contained: don't rely on an earlier test's fixture
    docs = load_corpus(KNOWLEDGE_DIR)
    emb = HashingEmbedder(64)
    with SessionLocal() as db:
        db.query(KbChunk).delete()
        db.query(KbDocument).delete()
        db.commit()
        first = sync_corpus(db, docs, emb)
        assert first.added == len(docs)
        assert first.chunks_embedded == db.query(KbChunk).count()
        again = sync_corpus(db, docs, emb)
        assert (again.added, again.updated, again.unchanged) == (0, 0, len(docs))

        changed = [Document(**{**vars(docs[0]), "content_hash": "new"}), *docs[1:-1]]
        third = sync_corpus(db, changed, emb)
        assert (third.updated, third.removed) == (1, 1)

        index = load_index(db, changed, emb, min_dense=0.05)
        assert index.retrieval == "hybrid"
        assert len(index.chunks) == db.query(KbChunk).count()
        vec = np.frombuffer(db.query(KbChunk).first().embedding, dtype=np.float32)
        assert vec.shape == (64,)


# ---------------------------------------------------------------- answering + citations


def test_search_result_blocks_shape():
    hits = KB.search("free look period", k=2)
    blocks = search_result_blocks(hits)
    assert blocks[0]["type"] == "search_result"
    assert blocks[0]["source"].startswith("kb://")
    assert blocks[0]["citations"] == {"enabled": True}
    assert blocks[0]["content"][0]["type"] == "text"


def test_extractive_answer_quotes_relevant_sentences():
    hits = KB.search("How long is a quote valid?", k=3)
    answer = extractive_answer("How long is a quote valid?", hits)
    assert "7 days" in answer


def test_snippet_truncates_on_word_boundary():
    assert snippet("a " * 300, 20).endswith("…")
    assert snippet("short") == "short"


def test_render_cited_numbers_sources_in_order_of_use():
    content = [
        SimpleNamespace(type="thinking", thinking=""),
        cited_block("Cover starts after 36 months.", "kb://a#1"),
        text_block(" Also, "),
        cited_block("the free look is 15 days.", "kb://b#2", "kb://a#1"),
    ]
    text, order = render_cited(content)
    assert text == "Cover starts after 36 months. [1] Also, the free look is 15 days. [2] [1]"
    assert order == ["kb://a#1", "kb://b#2"]


# ---------------------------------------------------------------- endpoints


def test_kb_stats_and_public_search(client):
    stats = client.get("/api/advisor/kb/stats").json()
    assert stats["documents"] >= 12
    assert stats["retrieval"] == "hybrid"
    assert stats["embedder"].startswith("hashing")
    res = client.get("/api/advisor/kb/search", params={"q": "zero depreciation", "k": 3}).json()
    assert res["results"][0]["n"] == 1
    assert "depreciation" in res["results"][0]["snippet"].lower()
    assert client.get("/api/advisor/kb/search", params={"q": "x"}).status_code == 422


def test_ask_requires_login(client):
    assert client.post("/api/advisor/ask", json={"question": "free look?"}).status_code == 401


def test_ask_offline_answers_with_sources(client):
    res = client.post(
        "/api/advisor/ask", json={"question": "How long is the free-look period?"}, headers=auth()
    ).json()
    assert res["mode"] == "offline"
    assert res["found"] is True
    assert "15" in res["answer"]
    assert res["sources"][0]["n"] == 1
    assert res["fallback_reason"] == "not_configured"


def test_ask_off_topic_says_not_found(client):
    res = client.post(
        "/api/advisor/ask", json={"question": "who won the cricket world cup"}, headers=auth()
    ).json()
    assert res["found"] is False
    assert res["sources"] == []
    assert "couldn't find" in res["answer"]


def test_ask_with_claude_sends_search_results_and_maps_citations(client):
    holder = {}

    def scripted(**params):
        holder["params"] = params
        source = params["messages"][0]["content"][0]["source"]
        return response([cited_block("Pre-existing diseases are covered after 36 months.", source)])

    advisor = make_advisor([])
    advisor.client.beta.messages.create = scripted
    use_advisor(advisor)
    res = client.post(
        "/api/advisor/ask",
        json={"question": "Lotus Complete Care pre-existing waiting period", "category": "health"},
        headers=auth(),
    ).json()
    assert res["mode"] == "ai"
    assert res["answer"].endswith("[1]")
    assert res["sources"][0]["title"] == "Health plan wordings"
    content = holder["params"]["messages"][0]["content"]
    assert content[0]["type"] == "search_result"
    assert content[-1] == {
        "type": "text",
        "text": "Lotus Complete Care pre-existing waiting period",
    }
    assert "only facts" in holder["params"]["system"]
    assert "tools" not in holder["params"]


def test_ask_falls_back_when_claude_output_is_empty(client):
    use_advisor(make_advisor([response([], stop_reason="end_turn")]))
    res = client.post(
        "/api/advisor/ask", json={"question": "what is IDV for a car"}, headers=auth()
    ).json()
    assert res["mode"] == "offline"
    assert res["fallback_reason"] == "bad_output"


def test_chat_kb_tool_returns_search_results_and_reply_cites_them(client):
    seen = {}

    def first(**params):
        return response(
            [
                tool_block(
                    "search_knowledge_base", {"query": "suicide exclusion", "category": "life"}
                )
            ],
            stop_reason="tool_use",
        )

    def second(**params):
        tool_content = params["messages"][-1]["content"][0]["content"]
        seen["blocks"] = tool_content
        return response(
            [cited_block("80% of premiums are refunded in year one.", tool_content[0]["source"])]
        )

    advisor = make_advisor([])
    calls = iter([first, second])
    advisor.client.beta.messages.create = lambda **p: next(calls)(**p)
    use_advisor(advisor)
    body = client.post(
        "/api/advisor/chat", json={"message": "Is suicide covered on term plans?"}, headers=auth()
    ).json()
    assert body["mode"] == "ai"
    assert body["tools_used"] == ["search_knowledge_base"]
    assert seen["blocks"][0]["type"] == "search_result"
    assert body["reply"].endswith("[1]")
    assert body["sources"][0]["section"] == "Suicide exclusion"
    assert json.dumps(body["sources"])  # serialisable


def test_chat_kb_tool_with_no_results_is_not_an_error(client):
    def first(**params):
        return response(
            [tool_block("search_knowledge_base", {"query": "cricket scores", "category": "any"})],
            stop_reason="tool_use",
        )

    def second(**params):
        result = params["messages"][-1]["content"][0]
        assert result["is_error"] is False
        assert "No relevant passages" in result["content"]
        return response([text_block("I couldn't find that in InsureHub's documents.")])

    advisor = make_advisor([])
    calls = iter([first, second])
    advisor.client.beta.messages.create = lambda **p: next(calls)(**p)
    use_advisor(advisor)
    body = client.post("/api/advisor/chat", json={"message": "cricket?"}, headers=auth()).json()
    assert body["sources"] == []


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("# Title", (1, "Title")),
        ("### Waiting periods  ", (3, "Waiting periods")),
        ("#### too deep", None),
        ("#no-space", None),
        ("#   ", None),
        ("plain text", None),
        ("#" * 3 + " " + "x " * 5000, (3, ("x " * 5000).strip())),  # long line: linear time
    ],
)
def test_parse_heading(line, expected):
    assert parse_heading(line) == expected
