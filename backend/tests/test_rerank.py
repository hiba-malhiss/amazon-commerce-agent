"""Regression tests for the rerank step (`nodes/rerank.py`, `routing.route_after_rag_search`).

ISSUE: cosine similarity can't tell "answers the question" from "same topic" (measured: the
score ranges overlap), so a related chunk was stretched into an invented policy (e.g. "can I
cancel after it ships?"). A cross-encoder now reranks the chunks and labels each "high" or "low"
(at or above the rerank threshold or not), like AUI. A hard cut was tried first, but no
threshold separated answerable questions ("headphones" → "electronics" scored 0.31) from
related-only ones, so weak chunks are kept, labelled, and the reply decides.

The cross-encoder is replaced by fixed scores, so these tests don't download a model.
"""

import asyncio

import pytest

from app.agent.nodes import rerank as rerank_module
from app.agent.routing import route_after_rag_search
from app.configurations.integrations.policies_rag import POLICIES_RAG


def chunk(chunk_id: str, cosine: float) -> dict:
    return {
        "chunk_id": chunk_id,
        "content": f"text of {chunk_id}",
        "document_id": "d1",
        "filename": "store-policies.pdf",
        "page_start": 1,
        "page_end": 1,
        "section_title": f"Section {chunk_id}",
        "score": cosine,
    }


def search_state(chunks: list[dict], status: str = "success") -> dict:
    return {
        "id": "r1",
        "request": {"tool": "search_policies", "parameters": {"query": "Can I cancel?"}},
        "outcome": {
            "id": "r1",
            "status": status,
            "result": {"type": "chunks", "chunks": chunks},
            "missing_parameters": [],
            "error": None,
        },
    }


@pytest.fixture
def rerank_scores(monkeypatch):
    """Replace the cross-encoder: `scores` maps chunk id → rerank score."""
    scores: dict[str, float] = {}

    async def fake_rerank(query, chunks, model_name):
        scored = [{**c, "rerank_score": scores[c["chunk_id"]]} for c in chunks]
        return sorted(scored, key=lambda c: c["rerank_score"], reverse=True)

    monkeypatch.setattr(rerank_module, "rerank_chunks", fake_rerank)
    monkeypatch.setattr(rerank_module, "get_stream_writer", lambda: lambda event: None)
    return scores


def rerank(state: dict) -> dict:
    return asyncio.run(rerank_module.rerank_node(state))


# ---- Routing: only a search that found chunks is reranked ----


def test_a_search_with_chunks_is_reranked():
    assert route_after_rag_search(search_state([chunk("a", 0.5)])) == "rerank"


def test_a_search_without_relevant_chunks_is_not_reranked():
    assert route_after_rag_search(search_state([], "no_relevant_results")) == "done"


def test_a_failed_search_is_not_reranked():
    state = search_state([])
    state["outcome"]["status"] = "fail"
    assert route_after_rag_search(state) == "done"


# ---- The rerank node ----


def test_chunks_are_reordered_by_rerank_score_and_labelled(rerank_scores):
    rerank_scores.update({"a": 0.20, "b": 0.99, "c": 0.95})  # cosine order: a, b, c
    outcome = rerank(search_state([chunk("a", 0.6), chunk("b", 0.5), chunk("c", 0.4)]))["outcome"]
    assert outcome["status"] == "success"
    chunks = outcome["result"]["chunks"]
    assert [c["chunk_id"] for c in chunks] == ["b", "c", "a"]
    assert [c["relevance"] for c in chunks] == ["high", "high", "low"]


# "headphones" vs a policy that says "electronics": a weak score, but the answer. It's kept
# (labelled low) for the reply to judge, not dropped
def test_low_chunks_are_kept_for_the_reply_to_judge(rerank_scores):
    rerank_scores.update({"returns": 0.31, "tracking": 0.01})
    outcome = rerank(search_state([chunk("returns", 0.49), chunk("tracking", 0.48)]))["outcome"]
    assert outcome["status"] == "success"
    assert [(c["chunk_id"], c["relevance"]) for c in outcome["result"]["chunks"]] == [
        ("returns", "low"),
        ("tracking", "low"),
    ]


def test_at_most_rerank_top_k_chunks_are_kept(rerank_scores):
    many = [chunk(str(i), 0.5) for i in range(POLICIES_RAG.rerank_top_k + 3)]
    rerank_scores.update({c["chunk_id"]: 0.99 for c in many})
    outcome = rerank(search_state(many))["outcome"]
    assert len(outcome["result"]["chunks"]) == POLICIES_RAG.rerank_top_k


# Reranking is a quality step: if the model fails, the search's own chunks are kept
def test_a_failing_reranker_keeps_the_search_results(monkeypatch):
    async def broken(query, chunks, model_name):
        raise RuntimeError("model not available")

    monkeypatch.setattr(rerank_module, "rerank_chunks", broken)
    monkeypatch.setattr(rerank_module, "get_stream_writer", lambda: lambda event: None)
    assert rerank(search_state([chunk("a", 0.5)])) == {}
