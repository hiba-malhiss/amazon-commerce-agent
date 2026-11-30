from typing import Literal

from langgraph.types import Send

from app.agent.state import AgentState, ToolRequestState
from app.configurations.integrations.registry import tool_integration
from app.configurations.schemas import APIIntegrationConfig, RAGIntegrationConfig

type ToolRoute = Literal["api_call", "rag_search", "missing_info", "fail"]
type SearchRoute = Literal["rerank", "done"]
type ApiRoute = Literal["check_results", "done"]
type CheckRoute = Literal["api_call", "done"]


def route_after_params_check(state: ToolRequestState) -> ToolRoute:
    """Missing parameters or a failed check end there; a ready tool runs the way its
    integration works: a document search for RAG, an API call otherwise."""
    step = state.get("next_step", "fail")
    if step != "integration":
        return step

    integration = tool_integration(state["request"]["tool"])
    return "rag_search" if isinstance(integration, RAGIntegrationConfig) else "api_call"


def route_after_rag_search(state: ToolRequestState) -> SearchRoute:
    """Rerank only a search that found chunks, for an integration with a rerank model."""
    outcome = state.get("outcome")
    integration = tool_integration(state["request"]["tool"])
    found_chunks = outcome is not None and outcome["status"] == "success"
    has_reranker = isinstance(integration, RAGIntegrationConfig) and integration.rerank_model
    return "rerank" if found_chunks and has_reranker else "done"


def route_after_api_call(state: ToolRequestState) -> ApiRoute:
    """Check the results of a call that found some and used a parameter its integration's
    results check can drop (e.g. a sorted search): only then can a retry change them. A retry's
    call always goes back to the check, which keeps the first results if it found nothing."""
    if state.get("retries", 0) > 0:
        return "check_results"
    outcome = state.get("outcome")
    integration = tool_integration(state["request"]["tool"])
    if (
        outcome is None
        or outcome["status"] != "success"
        or not isinstance(integration, APIIntegrationConfig)
        or integration.results_check is None
        or not (outcome["result"] or {}).get("entities")
    ):
        return "done"
    parameters = state["request"]["parameters"]
    used = any(parameters.get(code) is not None for code in integration.results_check.drop_on_retry)
    return "check_results" if used else "done"


def route_after_check_results(state: ToolRequestState) -> CheckRoute:
    """Back to the integration when the check dropped parameters to search again."""
    return "api_call" if state.get("next_step") == "retry" else "done"


def dispatch_requests(state: AgentState) -> list[Send] | str:
    """Each ready request runs on its own. A turn with no request at all (a greeting, thanks,
    a question about the results on screen, out of scope) goes to the general dialogue."""
    resolved = state.get("resolved_requests", [])

    # Dispatch ready requests independently
    sends = [
        Send(
            "tool_workflow",
            {
                "id": item["id"],
                "request": item["request"],
            },
        )
        for item in resolved
        if item["status"] == "ready"
    ]

    if sends:
        return sends
    return "collect" if resolved else "general_dialogue"
