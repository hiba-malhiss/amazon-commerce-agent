from typing import Literal

from langgraph.config import get_stream_writer

from app.agent.state import AgentState, AgentStateUpdate
from app.agent.utils.entities import visible_briefs
from app.configurations.agent import GENERAL_DIALOGUE_GUIDELINES

# The id the trace groups this step under, as if it were a request
GENERAL_DIALOGUE_ID = "general_dialogue"

type DialogueReason = Literal["out_of_scope", "visible_results", "no_request"]


def dialogue_reason(state: AgentState) -> DialogueReason:
    """Why the turn has no tool: out of scope, results on screen to answer from, or neither
    (a greeting, thanks)."""
    if state.get("out_of_scope", False):
        return "out_of_scope"
    lists = visible_briefs(state.get("visible_entities", []), state.get("entities", {}))
    return "visible_results" if lists and lists[0] else "no_request"


def general_dialogue_node(state: AgentState) -> AgentStateUpdate:
    """The tool of turns where no tool is selected (a general dialogue fallback): it calls
    nothing, it shows in the trace and its guidelines go into the reply prompt."""
    writer = get_stream_writer()
    started = {"request_id": GENERAL_DIALOGUE_ID}
    writer({"node": "general_dialogue", "status": "started", "data": started})

    lists = visible_briefs(state.get("visible_entities", []), state.get("entities", {}))
    writer(
        {
            "node": "general_dialogue",
            "status": "completed",
            "data": {
                **started,
                "reason": dialogue_reason(state),
                "visible_results": len(lists[0]) if lists else 0,
                "guidelines": GENERAL_DIALOGUE_GUIDELINES.strip(),
            },
        }
    )
    return {}
