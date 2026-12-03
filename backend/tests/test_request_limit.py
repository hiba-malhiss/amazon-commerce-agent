"""Regression tests for the limit on requests per turn (`request_resolver`).

ISSUE: "make it under $30" became one request pointing at six cards. The limit was counted
before that request was split into one per card, so six review lookups ran, and their results
(~2,700 tokens each) overflowed the reply's budget: the user got "Sorry, I couldn't complete
your request". And "compare all of them" (ten requests) was refused with an internal message
("Too many requests. Ask the user to prioritize."), which the reply turned into "the information
doesn't cover it". Now the limit counts the split requests, the first ones (up to the limit) run
and the reply says how many were left out, and the reply budget is set from the limits that
bound it.
"""

import pytest
from langchain_core.messages import HumanMessage

from app.agent.nodes import request_resolver as resolver_module
from app.agent.nodes.request_resolver import request_resolver_node
from app.agent.utils.json_values import MAX_LIST_ITEMS, MAX_TEXT_CHARS
from app.core.settings import settings


@pytest.fixture(autouse=True)
def no_events(monkeypatch):
    monkeypatch.setattr(resolver_module, "get_stream_writer", lambda: lambda event: None)


def product(n: int) -> dict:
    return {
        "reference": f"product_P{n}",
        "position": n,
        "entity_code": "product",
        "attributes": {"product_id": f"P{n}", "product_name": f"Item {n}"},
    }


CARDS = 10
SCREEN = {
    "messages": [HumanMessage(content="reviews of these")],
    "entities": {f"product_P{n}": product(n) for n in range(1, CARDS + 1)},
    "visible_entities": [
        {"items": [{"reference": f"product_P{n}", "request_id": "s1"} for n in range(1, CARDS + 1)]}
    ],
    "recent_requests": [
        {
            "id": "s1",
            "status": "ready",
            "request": {
                "question": "q",
                "tool": "search_products",
                "referenced_entities": [],
                "parameters": {"product_name": "backpack"},
                "relation": "new",
                "source_request_id": None,
            },
        }
    ],
}


def reviews_of(positions: list[int]) -> dict:
    return {
        "question": "q",
        "tool": "product_reviews",
        "reference_positions": positions,
        "referenced_entities": [],
        "reference_quote": None,
        "parameters": [],
        "relation": "new",
        "source_request_id": None,
    }


def resolve(requests: list[dict]) -> list[dict]:
    return request_resolver_node({**SCREEN, "requests": requests})["resolved_requests"]


def test_one_request_for_many_cards_counts_each_card():
    limit = settings.max_requests_per_turn
    resolved = resolve([reviews_of(list(range(1, limit + 2)))])
    assert [r["status"] for r in resolved] == ["ready"] * limit + ["needs_clarification"]


def test_the_limit_itself_is_allowed():
    resolved = resolve([reviews_of(list(range(1, settings.max_requests_per_turn + 1)))])
    assert [r["status"] for r in resolved] == ["ready"] * settings.max_requests_per_turn


def test_over_the_limit_the_first_ones_run_and_the_rest_are_named():
    limit = settings.max_requests_per_turn
    resolved = resolve([reviews_of([n]) for n in range(1, CARDS + 1)])
    ready = [r for r in resolved if r["status"] == "ready"]
    assert [r["request"]["referenced_entities"] for r in ready] == [
        [f"product_P{n}"] for n in range(1, limit + 1)
    ]
    note = resolved[-1]["error"]
    assert f"first {limit} of the {CARDS}" in note
    assert f"other {CARDS - limit}" in note


def test_the_reply_budget_fits_the_largest_turn():
    # The biggest result: a product's reviews, a sample of MAX_LIST_ITEMS reviews of up to
    # MAX_TEXT_CHARS each (~4 chars a token), plus its summary and fields (~1,200 tokens)
    reviews = MAX_LIST_ITEMS * MAX_TEXT_CHARS // 4 + 1_200
    on_screen = settings.max_cards_per_reply * 60  # the cards' briefs, given with no new cards
    largest = (
        600 + settings.max_requests_per_turn * reviews + on_screen + settings.max_history_tokens
    )
    assert settings.max_response_input_tokens >= largest
