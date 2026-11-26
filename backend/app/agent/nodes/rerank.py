import time

from langgraph.config import get_stream_writer

from app.agent.state import ToolRequestState, ToolRequestUpdate
from app.agent.utils.timing import elapsed_ms
from app.configurations.integrations.registry import tool_integration
from app.configurations.schemas import RAGIntegrationConfig
from app.knowledge_base.services.reranking import rerank_chunks


async def rerank_node(state: ToolRequestState) -> ToolRequestUpdate:
    """Rerank the chunks rag_search found, and keep the best ones that really answer the query.

    Runs only after a search that found chunks, for an integration with a rerank model. If no
    chunk reaches the rerank threshold, the outcome becomes no_relevant_results, so the reply
    says the information isn't available instead of stretching a related chunk into an answer.
    """
    writer = get_stream_writer()
    request = state["request"]
    integration = tool_integration(request["tool"])
    outcome = state["outcome"]
    if not isinstance(integration, RAGIntegrationConfig) or not integration.rerank_model:
        return {}

    rag_query = str(request["parameters"][integration.query_parameter])
    chunks = outcome["result"]["chunks"]
    writer(
        {
            "node": "rerank",
            "status": "started",
            "data": {
                "request_id": state["id"],
                "model": integration.rerank_model,
                "chunks": len(chunks),
            },
        }
    )

    started = time.perf_counter()
    try:
        ranked = await rerank_chunks(rag_query, chunks, integration.rerank_model)
    except Exception as error:
        # Reranking is a quality step: if it fails, keep the search's own chunks
        writer(
            {
                "node": "rerank",
                "status": "failed",
                "data": {"request_id": state["id"], "error": str(error)},
            }
        )
        return {}

    threshold = integration.rerank_threshold
    kept = [c for c in ranked if threshold is None or c["rerank_score"] >= threshold]
    kept = kept[: integration.rerank_top_k]

    writer(
        {
            "node": "rerank",
            "status": "completed",
            "data": {
                "request_id": state["id"],
                "duration_ms": elapsed_ms(started),
                "rerank_threshold": threshold,
                "kept": len(kept),
                "chunks": [
                    {
                        "chunk_id": chunk["chunk_id"],
                        "section": chunk["section_title"],
                        "score": chunk["score"],
                        "rerank_score": chunk["rerank_score"],
                    }
                    for chunk in ranked
                ],
            },
        }
    )
    return {
        "outcome": {
            **outcome,
            "status": "success" if kept else "no_relevant_results",
            "result": {"type": "chunks", "chunks": kept},
        }
    }
