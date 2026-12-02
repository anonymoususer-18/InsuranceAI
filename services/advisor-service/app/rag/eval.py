"""Retrieval evaluation: hit@1, hit@3, hit@5 and MRR per retriever on a labelled question set.

    python -m app.rag.eval                       # real embedding model (bge-small via fastembed)
    python -m app.rag.eval --embedder hash       # offline, deterministic
    python -m app.rag.eval --min-hit3 0.9        # exit 1 if hybrid hit@3 is below 0.9

A hit means a returned chunk comes from the expected document AND its heading contains the
expected section. Run from services/advisor-service.
"""

import argparse
import json
import sys
from pathlib import Path

from app.rag.chunking import load_corpus
from app.rag.embeddings import make_embedder
from app.rag.index import KnowledgeIndex

HERE = Path(__file__).resolve().parents[2]
DEFAULT_SET = HERE / "eval" / "rag_eval.jsonl"
DEFAULT_CORPUS = HERE / "knowledge"


def load_set(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def evaluate(index: KnowledgeIndex, cases: list[dict], mode: str) -> dict[str, float]:
    hits_at = {1: 0, 3: 0, 5: 0}
    rr = 0.0
    misses = []
    for case in cases:
        results = index.search(case["q"], k=5, mode=mode)  # type: ignore[arg-type]
        rank = next(
            (i + 1 for i, h in enumerate(results)
             if h.doc_id == case["doc"] and case["section"] in h.heading),
            None,
        )  # fmt: skip
        if rank:
            rr += 1 / rank
            for k in hits_at:
                hits_at[k] += rank <= k
        else:
            misses.append(case["q"])
    n = len(cases)
    return {
        "hit@1": hits_at[1] / n,
        "hit@3": hits_at[3] / n,
        "hit@5": hits_at[5] / n,
        "mrr": rr / n,
        "misses": misses,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedder", default="fastembed", choices=["fastembed", "hash", "none"])
    parser.add_argument("--model", default="BAAI/bge-small-en-v1.5")
    parser.add_argument("--cache", default=str(HERE.parents[1] / "data" / "models"))
    parser.add_argument("--min-dense", type=float, default=None)
    parser.add_argument("--min-hit3", type=float, default=0.0)
    args = parser.parse_args()

    embedder = make_embedder(args.embedder, args.model, args.cache)
    min_dense = (
        args.min_dense
        if args.min_dense is not None
        else (0.6 if args.embedder == "fastembed" else 0.05)
    )
    index = KnowledgeIndex.build(load_corpus(DEFAULT_CORPUS), embedder, min_dense)
    cases = load_set(DEFAULT_SET)
    modes = ["bm25", "dense", "hybrid"] if embedder else ["bm25"]
    print(f"RAG retrieval eval: {len(cases)} questions, {len(index.chunks)} chunks, "
          f"embedder={index.embedder_name or 'none'}")  # fmt: skip
    print(f"{'retriever':<9} {'hit@1':>6} {'hit@3':>6} {'hit@5':>6} {'MRR':>6}")
    results = {}
    for mode in modes:
        r = evaluate(index, cases, mode)
        results[mode] = r
        print(
            f"{mode:<9} {r['hit@1']:>6.2f} {r['hit@3']:>6.2f} {r['hit@5']:>6.2f} {r['mrr']:>6.2f}"
        )
    final = results["hybrid" if embedder else "bm25"]
    for q in final["misses"]:
        print(f"  miss: {q}")
    ok = final["hit@3"] >= args.min_hit3
    print(f"{'PASS' if ok else 'FAIL'}: hit@3 {final['hit@3']:.2f} (threshold {args.min_hit3:.2f})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
