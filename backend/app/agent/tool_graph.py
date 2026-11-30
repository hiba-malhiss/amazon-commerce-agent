from langgraph.graph import END, START, StateGraph

from app.agent.nodes.api_call import api_call_node
from app.agent.nodes.check_results import check_results_node
from app.agent.nodes.missing_info import missing_info_node
from app.agent.nodes.params_check import params_check_node
from app.agent.nodes.rag_search import rag_search_node
from app.agent.nodes.rerank import rerank_node
from app.agent.routing import (
    route_after_api_call,
    route_after_check_results,
    route_after_params_check,
    route_after_rag_search,
)
from app.agent.state import ToolRequestState


def build_tool_graph():
    graph = StateGraph(ToolRequestState)

    # Register nodes
    graph.add_node("params_check", params_check_node)
    graph.add_node("api_call", api_call_node)
    graph.add_node("rag_search", rag_search_node)
    graph.add_node("check_results", check_results_node)
    graph.add_node("rerank", rerank_node)
    graph.add_node("missing_info", missing_info_node)

    graph.add_edge(START, "params_check")
    # Route based on parameter validation ("fail" = unknown tool, outcome already set)
    graph.add_conditional_edges(
        "params_check",
        route_after_params_check,
        {
            "api_call": "api_call",
            "rag_search": "rag_search",
            "missing_info": "missing_info",
            "fail": END,
        },
    )
    graph.add_conditional_edges(
        "api_call", route_after_api_call, {"check_results": "check_results", "done": END}
    )
    # Too few matching results: the check drops parameters and calls the integration again
    graph.add_conditional_edges(
        "check_results", route_after_check_results, {"api_call": "api_call", "done": END}
    )
    graph.add_conditional_edges(
        "rag_search", route_after_rag_search, {"rerank": "rerank", "done": END}
    )
    graph.add_edge("rerank", END)
    graph.add_edge("missing_info", END)

    return graph.compile()
