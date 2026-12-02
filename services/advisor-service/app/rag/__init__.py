"""Retrieval-augmented generation over the InsureHub knowledge base.

Pipeline:  markdown corpus -> heading-aware chunks -> (BM25 index + dense embeddings)
           -> hybrid search fused with Reciprocal Rank Fusion -> cited answer.

This package is deliberately free of app config / FastAPI imports so it can be unit-tested and
run from the evaluation CLI (`python -m app.rag.eval`) on its own.
"""
