"""Regression tests for a product id, which only a card the user points at supplies.

ISSUE: with no results on screen, "tell me more about the 2nd one" ran product details with no
id, and the reply asked the user for a "unique product identifier", which no user knows. The
model once sent an empty id and the API was called with `asin=`. Now an id the model writes is
ignored (only a referenced card supplies one), a blank one counts as missing, a place that isn't
on screen is asked about, and a missing id is asked for as "which product".
"""

import pytest
from langchain_core.messages import HumanMessage

from app.agent.nodes import request_resolver as resolver_module
from app.agent.nodes.params_check import is_missing
from app.agent.nodes.request_resolver import place_question, request_resolver_node
from app.agent.nodes.respond import missing_parameter


@pytest.fixture(autouse=True)
def no_events(monkeypatch):
    monkeypatch.setattr(resolver_module, "get_stream_writer", lambda: lambda event: None)


def request(tool="product_details", positions=(), references=(), parameters=(), **extra) -> dict:
    return {
        "question": "q",
        "tool": tool,
        "reference_positions": list(positions),
        "referenced_entities": list(references),
        "reference_quote": None,
        "parameters": [{"code": c, "operation": "set", "value": v} for c, v in parameters],
        "relation": "new",
        "source_request_id": None,
        **extra,
    }


def product(asin: str) -> dict:
    return {
        "reference": f"product_{asin}",
        "position": 1,
        "entity_code": "product",
        "attributes": {"product_id": asin, "product_name": f"Item {asin}"},
    }


SEARCH = {
    "id": "search1",
    "status": "ready",
    "request": {
        "question": "q",
        "tool": "search_products",
        "referenced_entities": [],
        "parameters": {"product_name": "earbuds"},
        "relation": "new",
        "source_request_id": None,
    },
}
SCREEN = {
    "entities": {f"product_{a}": product(a) for a in "ABC"},
    "visible_entities": [
        {"items": [{"reference": f"product_{a}", "request_id": "search1"} for a in "ABC"]}
    ],
    "recent_requests": [SEARCH],
}


def resolve(*requests, screen=None, message="tell me more") -> list[dict]:
    state = {
        "messages": [HumanMessage(content=message)],
        "requests": list(requests),
        **(screen or {}),
    }
    return request_resolver_node(state)["resolved_requests"]


def test_a_blank_value_is_missing():
    assert is_missing(None) and is_missing("") and is_missing("  ")
    assert not is_missing("B0C3HCD34R") and not is_missing(0)


def test_an_id_the_model_writes_is_ignored():
    [resolved] = resolve(request(parameters=[("product_id", "")]))
    assert resolved["status"] == "ready"
    assert "product_id" not in resolved["request"]["parameters"]

    [resolved] = resolve(request(parameters=[("product_id", "B0MADEUP")]))
    assert "product_id" not in resolved["request"]["parameters"]


def test_the_id_comes_from_the_card_pointed_at():
    [resolved] = resolve(request(positions=[2], source_request_id="search1"), screen=SCREEN)
    assert resolved["status"] == "ready"
    assert resolved["request"]["parameters"]["product_id"] == "B"


def test_an_inherited_id_stays():
    details = {
        **SEARCH,
        "id": "details1",
        "request": {
            **SEARCH["request"],
            "tool": "product_details",
            "parameters": {"product_id": "A"},
        },
    }
    [resolved] = resolve(
        request(tool="product_reviews", relation="follow_up", source_request_id="details1"),
        screen={"recent_requests": [details]},
    )
    assert resolved["request"]["parameters"]["product_id"] == "A"


def test_a_place_with_no_results_on_screen_is_asked_about():
    [resolved] = resolve(request(positions=[2]))
    assert resolved["status"] == "needs_clarification"
    assert "no results on screen" in resolved["error"]


def test_a_place_past_the_last_card_is_asked_about():
    [resolved] = resolve(request(positions=[15]), screen=SCREEN)
    assert resolved["status"] == "needs_clarification"
    assert resolved["error"] == "There are only 3 results on screen. Which one do you mean?"


def test_a_place_on_screen_needs_no_question():
    assert place_question([1, 3], ["a", "b", "c"]) is None


def test_a_missing_id_is_asked_as_which_product():
    asked = missing_parameter("product_id")
    assert "description" not in asked
    assert "Which product do you mean?" in asked["question"]


def test_other_parameters_are_asked_by_their_description():
    assert "description" in missing_parameter("product_name")
