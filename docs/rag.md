# RAG: retrieval-augmented answers over InsureHub's documents

The advisor-service answers coverage, claims, tax and platform questions from a curated knowledge
base instead of the model's memory, and cites the passages it used.

```mermaid
flowchart LR
  K[knowledge/*.md<br/>12 docs, front matter] --> C[Heading-aware chunker<br/>contextual headers]
  C --> E[bge-small-en-v1.5<br/>ONNX via fastembed, 384-d]
  C --> B[BM25 index]
  E --> S[(SQLite: kb_documents,<br/>kb_chunks + vectors)]
  Q[Question] --> H{Hybrid search}
  S --> H
  B --> H
  H -->|weighted RRF + relevance gate| P[Top-k passages]
  P -->|search_result blocks| CL[Claude claude-opus-5-5]
  CL -->|answer + citations| UI[Help centre / Hub chat<br/>numbered sources]
  P -->|no API key / API error| X[Extractive answer<br/>IDF-weighted sentences]
  X --> UI
```

## Pipeline

| Stage | Implementation | Where |
|---|---|---|
| Corpus | 12 markdown files with front matter (`title`, `category`, `doc_type`): policy wordings for all 15 plans, guides per insurance type, claims process, tax benefits, platform rules, glossary | `services/advisor-service/knowledge/` |
| Chunking | Split on `##`/`###` headings; sections over 1,100 chars split on paragraphs; each chunk keeps its heading path, which is prepended to the indexed text ("contextual chunk header") so "Waiting periods" knows which plan it belongs to | `app/rag/chunking.py` |
| Embeddings | `BAAI/bge-small-en-v1.5` (384-d) run locally with ONNX Runtime via `fastembed`; no API key, no data leaves the machine; model baked into the Docker image | `app/rag/embeddings.py` |
| Lexical index | Okapi BM25 (k1 1.5, b 0.75) with stop words and light stemming | `app/rag/bm25.py` |
| Storage | `kb_documents` and `kb_chunks` tables (vectors as float32 blobs) in the advisor's own SQLite DB; ingestion at startup is incremental by content hash and embedding model | `app/rag/store.py`, `app/knowledge.py` |
| Retrieval | Hybrid: top 25 from BM25 and from cosine similarity, fused with weighted Reciprocal Rank Fusion (k 60, BM25 weight 0.7); optional category filter keeps `general` docs | `app/rag/index.py` |
| Relevance gate | A hit is kept if dense ≥ 0.60, or BM25 ≥ 6.0 with dense ≥ 0.50; otherwise the question is treated as off-topic | `app/rag/index.py` |
| Generation | Passages go to Claude as `search_result` content blocks with citations enabled; the answer's `search_result_location` citations are mapped back to numbered sources | `app/llm.py` (`ask`, `render_cited`) |
| Chat | Tool `search_knowledge_base` returns the same blocks inside the tool result, so chat replies are cited too | `app/tools.py` |
| Offline | Without Claude: the best sentences from the top passages, IDF-weighted so rare terms ("80D", "MWPA") dominate | `app/rag/answering.py` |

## Endpoints

- `GET /api/advisor/kb/stats`: document and chunk counts, retrieval mode, embedder.
- `GET /api/advisor/kb/search?q=&category=&k=` (public, no LLM): ranked passages.
- `POST /api/advisor/ask` (login): `{answer, found, mode, sources[]}`.
- `POST /api/advisor/chat`: replies now include `sources[]` when knowledge was used.

## Evaluation

`eval/rag_eval.jsonl` holds 47 labelled questions: 37 paraphrased questions and 10 keyword queries,
each with the document and section that answers it. Run with
`python -m app.rag.eval` from `services/advisor-service` (also a `verify` stage that fails if hybrid
hit@3 falls below 0.88).

Results with bge-small, 102 chunks (measured 2026-12-02):

| Retriever | hit@1 | hit@3 | hit@5 | MRR | MRR paraphrase | MRR keyword |
|---|---|---|---|---|---|---|
| BM25 only | 0.72 | 0.87 | 0.89 | 0.79 | 0.74 | **1.00** |
| Dense only | **0.81** | 0.85 | 0.91 | 0.84 | **0.87** | 0.72 |
| **Hybrid (shipped)** | **0.81** | **0.91** | **0.91** | **0.86** | 0.83 | 0.95 |

How the shipped settings were chosen:

1. Plain RRF with a dense-only gate first scored *worse* than dense alone on paraphrased questions.
   Adding keyword queries showed why: BM25 is perfect on exact terms and the gate was discarding those
   matches because short keywords embed weakly.
2. The gate now accepts strong lexical evidence (BM25 ≥ 6) when meaning is at least moderate
   (dense ≥ 0.50). Off-topic questions measured at dense ≤ 0.54 and BM25 ≤ 5, so they still return
   nothing ("who won the cricket world cup", "write me a python function").
3. A BM25 weight sweep (1.0 / 0.7 / 0.5 / 0.35) peaked at 0.7.

Unit tests use a deterministic hashing embedder (no model download) with its own measured gate
(0.20), plus a regression floor on the same eval set.

## Changing the knowledge base

Add or edit a markdown file in `knowledge/` with the front matter above, restart the service (only
changed files are re-embedded), then run `python -m app.rag.eval`. Add an eval question for every new
section you expect people to ask about.
