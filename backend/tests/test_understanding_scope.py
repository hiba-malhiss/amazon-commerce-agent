"""Regression tests for what Understanding calls out of scope.

ISSUE: Understanding (gpt-4.1-mini) called policy questions out of scope ("can I cancel an order
after it ships?"), though `search_policies` answers them. The schema's example for
`out_of_scope_reason` was "return policy question: no tool for store policies", written before
that tool existed, so it taught the model to refuse them; the eval dataset expected the same.

ISSUE: "book me a flight and show me laptops" dropped the laptops search: one `out_of_scope` flag
for the whole message read as "this turn is unsupported". Out of scope is now per request: the
unsupported task is a request with out_of_scope true and no tool, and code removes it from the
requests and sets the turn's out_of_scope and reason from it.

ISSUE: "I need a gift for my dad" was called out of scope: Understanding didn't see the agent's
objective, and the tool's description said "by product name". It now sees the objective, and
the description (config) says a need is searched for too.
"""

import asyncio

import pytest
from langchain_core.messages import HumanMessage

from app.agent.nodes import understand as module
from app.agent.prompts.understanding import UNDERSTANDING_PROMPT
from app.agent.schemas.understanding import Request, UnderstandingResult
from app.configurations.agent import AGENT_OBJECTIVE
from app.configurations.tools.registry import TOOLS
from app.configurations.tools.search_products import SEARCH_PRODUCTS
from evals.understanding.dataset import EXAMPLES


def test_the_out_of_scope_example_is_not_a_supported_task():
    description = Request.model_fields["out_of_scope"].description.lower()
    assert "polic" not in description
    for tool in TOOLS:
        assert tool.name.lower() not in description


def test_the_eval_expects_policy_questions_to_search_the_policies():
    policy_cases = [case for case in EXAMPLES if case["metadata"]["category"] == "policy"]
    assert len(policy_cases) >= 3
    for case in policy_cases:
        assert not case["outputs"]["out_of_scope"]
        assert [r["tool"] for r in case["outputs"]["requests"]] == ["search_policies"]


def understood(monkeypatch, result: UnderstandingResult) -> dict:
    """Runs the understand node with the model's answer stubbed."""

    class FakeLLM:
        async def structured_completion(self, messages, response_schema):
            return result

    monkeypatch.setattr(module, "llm_client", FakeLLM())
    monkeypatch.setattr(module, "get_stream_writer", lambda: lambda event: None)
    monkeypatch.setattr(module, "emit_prompt", lambda *args: None)
    state = {"messages": [HumanMessage(content="book me a flight and show me laptops")]}
    return asyncio.run(module.understand_node(state))


def test_a_mixed_message_keeps_the_supported_request(monkeypatch):
    laptops = Request(
        question="show me laptops",
        tool="search_products",
        parameters=[{"code": "product_name", "value": "laptops"}],
    )
    flight = Request(question="flight booking", out_of_scope=True)
    update = understood(monkeypatch, UnderstandingResult(requests=[laptops, flight]))
    assert [r["tool"] for r in update["requests"]] == ["search_products"]
    assert "out_of_scope" not in update["requests"][0]
    assert update["out_of_scope"] is True
    assert update["out_of_scope_reason"] == "flight booking"


def test_a_request_with_no_tool_is_out_of_scope(monkeypatch):
    update = understood(monkeypatch, UnderstandingResult(requests=[Request(question="weather")]))
    assert update["requests"] == []
    assert update["out_of_scope"] is True


def test_a_greeting_is_not_out_of_scope(monkeypatch):
    update = understood(monkeypatch, UnderstandingResult(requests=[]))
    assert update["requests"] == []
    assert update["out_of_scope"] is False
    assert update["out_of_scope_reason"] is None


def test_understanding_sees_the_objective():
    assert "{objective}" in UNDERSTANDING_PROMPT
    assert (
        UNDERSTANDING_PROMPT.format(
            objective=AGENT_OBJECTIVE,
            parameters="",
            tools="",
            recent_requests="",
            visible_results="",
        ).count(AGENT_OBJECTIVE)
        == 1
    )


@pytest.mark.parametrize("word", ["need", "gift"])
def test_the_search_tool_covers_a_need(word):
    assert word in SEARCH_PRODUCTS.description.lower()
