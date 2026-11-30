from langgraph.config import get_stream_writer

from app.agent.state import ToolRequestState, ToolRequestUpdate
from app.configurations.tools.registry import TOOLS_BY_CODE


def params_check_node(state: ToolRequestState) -> ToolRequestUpdate:
    writer = get_stream_writer()
    writer({"node": "params_check", "status": "started", "data": {"request_id": state["id"]}})

    # Get the current request
    request = state["request"]
    tool = TOOLS_BY_CODE.get(request["tool"])

    if tool is None:
        error = f"Unknown tool: {request['tool']}"
        writer(
            {
                "node": "params_check",
                "status": "failed",
                "data": {"request_id": state["id"], "error": error, "tool": request["tool"]},
            }
        )
        return {
            "next_step": "fail",
            "outcome": {
                "id": state["id"],
                "status": "fail",
                "result": None,
                "missing_parameters": [],
                "error": error,
            },
        }

    # Find required parameters with missing values (a blank text is missing too: an empty id
    # once reached the API as `asin=`)
    missing = [
        code for code in tool.required_parameters if is_missing(request["parameters"].get(code))
    ]
    next_step = "missing_info" if missing else "integration"

    # Parameter values are omitted; the api_call / rag_search event shows what is sent.
    # How the tool runs is decided by the edge after this node (route_after_params_check)
    writer(
        {
            "node": "params_check",
            "status": "completed",
            "data": {
                "request_id": state["id"],
                "next_step": next_step,
                "tool": request["tool"],
                "missing_parameters": missing,
            },
        }
    )
    return {"missing_parameters": missing, "next_step": next_step}


def is_missing(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())
