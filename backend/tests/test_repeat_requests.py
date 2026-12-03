"""Regression tests for a message that asks nothing new ("?", "🤔", "yes please").

ISSUE: Understanding read "?" or "yes please" (with nothing offered) as a follow-up of the last
request, so the resolver rebuilt the very same request and ran it again: the same paid search, or
the same policy answer, for nothing. Now a request identical to its tool's newest request (same
parameters and items) that succeeded is dropped, and a turn left with no request goes to the
general dialogue. A request that failed last time still runs again ("try again"), and an older
search the user goes back to ("back to the headphones") still runs.
"""

import asyncio
import json

import pytest
from langchain_core.messages import HumanMessage

from app.agent.nodes import collect as collect_module
from app.agent.nodes import request_resolver as resolver_module
from app.agent.nodes import respond as respond_module
from app.agent.nodes.collect import collect_node
from app.agent.nodes.request_resolver import request_resolver_node
from app.agent.routing import dispatch_requests


@pytest.fixture(autouse=True)
def no_events(monkeypatch):
    monkeypatch.setattr(resolver_module, "get_stream_writer", lambda: lambda event: None)
    monkeypatch.setattr(collect_module, "get_stream_writer", lambda: lambda event: None)


def search(request_id: str, name: str, status: str = "success") -> dict:
    return {
        "id": request_id,
        "status": "ready",
        "outcome_status": status,
        "request": {
            "question": name,
            "tool": "search_products",
            "referenced_entities": [],
            "parameters": {"product_name": name},
            "relation": "new",
            "source_request_id": None,
        },
    }


def follow_up(source_id: str, parameters=()) -> dict:
    return {
        "question": "?",
        "tool": "search_products",
        "reference_positions": [],
        "referenced_entities": [],
        "reference_quote": None,
        "parameters": [{"code": c, "operation": "set", "value": v} for c, v in parameters],
        "relation": "follow_up",
        "source_request_id": source_id,
    }


def resolve(recent: list[dict], requests: list[dict]) -> list[dict]:
    state = {
        "messages": [HumanMessage(content="?")],
        "entities": {},
        "visible_entities": [],
        "recent_requests": recent,
        "requests": requests,
    }
    return request_resolver_node(state)["resolved_requests"]


def test_the_same_request_again_is_dropped_and_goes_to_the_dialogue():
    resolved = resolve([search("s1", "earbuds")], [follow_up("s1")])
    assert resolved == []
    assert dispatch_requests({"resolved_requests": resolved}) == "general_dialogue"


def test_a_request_that_failed_runs_again():
    resolved = resolve([search("s1", "earbuds", status="fail")], [follow_up("s1")])
    assert [r["status"] for r in resolved] == ["ready"]


def test_a_change_runs():
    resolved = resolve([search("s1", "earbuds")], [follow_up("s1", [("max_price", 30)])])
    assert [r["request"]["parameters"] for r in resolved] == [
        {"product_name": "earbuds", "max_price": 30}
    ]


def test_going_back_to_an_older_search_runs():
    recent = [search("s1", "headphones"), search("s2", "laptops")]
    resolved = resolve(recent, [follow_up("s1")])
    assert [r["request"]["parameters"]["product_name"] for r in resolved] == ["headphones"]


def test_collect_saves_how_each_request_ended():
    ready = [search("r1", "earbuds"), search("r2", "tv")]
    for item in ready:
        item.pop("outcome_status")
    outcomes = [
        {"id": "r1", "status": "success", "result": None, "missing_parameters": [], "error": None},
        {"id": "r2", "status": "fail", "result": None, "missing_parameters": [], "error": "x"},
    ]
    state = {
        "resolved_requests": ready,
        "outcomes": outcomes,
        "visible_entities": [],
        "entities": {},
    }
    saved = collect_node(state)["recent_requests"]
    assert [r["outcome_status"] for r in saved] == ["success", "fail"]


def reply_input(monkeypatch, collected: list[dict]) -> dict:
    """The data the reply model gets for this turn (the model itself stubbed)."""
    seen: dict = {}

    class FakeLLM:
        async def ainvoke(self, messages):
            seen["data"] = json.loads(messages[-1].content.split("\n", 1)[1])
            return type("Reply", (), {"content": "ok"})()

    class FakeClient:
        llm = FakeLLM()

        async def structured_completion(self, messages, response_schema):
            await self.llm.ainvoke(messages)
            return response_schema(reply="ok", citations=[])

    monkeypatch.setattr(respond_module, "respond_llm_client", FakeClient())
    monkeypatch.setattr(respond_module, "get_stream_writer", lambda: lambda event: None)
    monkeypatch.setattr(respond_module, "emit_prompt", lambda *args: None)
    card = {
        "reference": "product_P1",
        "position": 1,
        "entity_code": "product",
        "attributes": {"product_id": "P1", "product_name": "Earbuds", "price": 20, "rating": 4.6},
    }
    state = {
        "messages": [HumanMessage(content="which one is the best, and your return policy?")],
        "collected_outcomes": collected,
        "visible_entities": [{"items": [{"reference": "product_P1", "request_id": "s1"}]}],
        "entities": {"product_P1": card},
    }
    asyncio.run(respond_module.respond_node(state))
    return seen["data"]


def test_a_turn_without_new_cards_still_sees_the_cards_on_screen(monkeypatch):
    policy = {
        "id": "p1",
        "status": "success",
        "result": {
            "type": "chunks",
            "chunks": [
                {"filename": "returns.md", "section_title": "Returns", "content": "30 days"}
            ],
        },
        "missing_parameters": [],
        "error": None,
    }
    data = reply_input(monkeypatch, [policy])
    assert [card["reference"] for card in data["visible_results"]] == ["product_P1"]
