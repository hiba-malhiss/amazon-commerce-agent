"""Regression tests for the general dialogue (`nodes/general_dialogue.py`, `dispatch_requests`).

ISSUE: a turn with no request (thanks, a greeting, "which one is the cheapest?", out of scope)
showed no tool in the trace, so it was unclear what handled it, and its rules were hard-coded in
the reply prompt. Such a turn now runs a general dialogue step: it is
never chosen by Understanding, it shows in the trace as a tool with its reason, and its guidelines
(configuration, not prompt) are added to the reply prompt.
"""

import pytest

from app.agent.nodes import general_dialogue as dialogue_module
from app.agent.prompts import generate_response
from app.agent.routing import dispatch_requests
from app.configurations.agent import AGENT_OBJECTIVE, GENERAL_DIALOGUE_GUIDELINES


@pytest.fixture
def events(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(dialogue_module, "get_stream_writer", lambda: sent.append)
    return sent


def visible(monkeypatch, lists):
    monkeypatch.setattr(dialogue_module, "visible_briefs", lambda *_: lists)


def test_a_turn_with_no_request_goes_to_the_general_dialogue():
    assert dispatch_requests({"resolved_requests": []}) == "general_dialogue"


def test_a_clarification_still_goes_to_collect():
    clarification = {"id": "r1", "status": "needs_clarification", "error": "Which size?"}
    assert dispatch_requests({"resolved_requests": [clarification]}) == "collect"


def test_ready_requests_run_their_tools():
    ready = {"id": "r1", "status": "ready", "request": {"tool": "search_products"}}
    sends = dispatch_requests({"resolved_requests": [ready]})
    assert [send.node for send in sends] == ["tool_workflow"]


@pytest.mark.parametrize(
    ("state", "lists", "reason"),
    [
        ({"out_of_scope": True}, [[{"number": 1}]], "out_of_scope"),
        ({}, [[{"number": 1}, {"number": 2}]], "visible_results"),
        ({}, [], "no_request"),
    ],
)
def test_the_trace_shows_why_no_tool_was_needed(monkeypatch, events, state, lists, reason):
    visible(monkeypatch, lists)

    assert dialogue_module.general_dialogue_node(state) == {}

    started, completed = events
    assert started == {
        "node": "general_dialogue",
        "status": "started",
        "data": {"request_id": "general_dialogue"},
    }
    assert completed["status"] == "completed"
    assert completed["data"]["request_id"] == "general_dialogue"  # grouped like a tool request
    assert completed["data"]["reason"] == reason
    assert completed["data"]["visible_results"] == (len(lists[0]) if lists else 0)
    assert completed["data"]["guidelines"] == GENERAL_DIALOGUE_GUIDELINES.strip()


def test_the_guidelines_come_from_config_into_the_reply_prompt():
    prompt = generate_response.NO_RESULTS_PROMPT.format(
        objective=AGENT_OBJECTIVE,
        general_dialogue_guidelines=GENERAL_DIALOGUE_GUIDELINES.strip(),
    )
    assert GENERAL_DIALOGUE_GUIDELINES.strip() in prompt
    assert '"out_of_scope"' in prompt


def test_the_general_dialogue_prompt_has_no_domain_wording():
    # The domain wording (results, searching) lives in the guidelines, in configuration
    for word in ("cheapest", "search", "store", "product", "shop"):
        assert word not in generate_response.NO_RESULTS_PROMPT.lower(), word
