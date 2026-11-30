"""Regression tests for the check of a sorted search's results (`nodes/check_results.py`).

ISSUE: sorting a broad keyword by price on the provider's side returned cheap accessories (a $3
"TV sticker" for "cheapest tv"), so the sort was removed. It's back with a check, configured on
the integration (`results_check`): a search that used a parameter in `drop_on_retry` has its
results checked by the model. Enough matches: only those are kept. Too few: the check drops
those parameters from the request (the user's own limits stay) and routes back to `api_call`,
once only (`retries` in the tool workflow's state). The retry's matches are kept, in the
provider's order, and the reply is told the order was dropped. A small local reranker can't
tell "tv" from TV accessories, so the check is an LLM call. The check's prompt is
domain-general.
"""

import asyncio

import httpx
import pytest

from app.agent.nodes import api_call
from app.agent.nodes import check_results as module
from app.agent.prompts.results_check import RESULTS_CHECK_PROMPT
from app.agent.routing import route_after_api_call, route_after_check_results
from app.configurations import validator
from app.configurations.integrations.amazon_product_search import AMAZON_PRODUCT_SEARCH
from app.configurations.schemas import ResultsCheckConfig


def product(asin: str, title: str, price: float | None = 10.0) -> dict:
    return {
        "reference": f"product_{asin}",
        "position": 1,
        "entity_code": "product",
        "attributes": {"product_id": asin, "product_name": title, "price": price},
    }


SORTED = [
    product("S1", "Screen Protector Sticker for 55 inch TV", 3),
    product("S2", "TV Remote Control", 5),
    product("T1", "TCL 32-Inch Smart TV", 99),
    product("S3", "HDMI Cable for TV", 6),
]
RELEVANT = [
    product("T2", "Hisense 40-Inch Smart TV", 180),
    product("S4", "TV Wall Mount", 20),
    product("T3", "Insignia 24-inch Fire TV", 90),
]
TVS = {"T1", "T2", "T3", "T4", "T5"}
SORTED_TV = {"product_name": "tv", "sort": "price_low_to_high", "max_price": 300}


def outcome(entities: list, status: str = "success") -> dict:
    return {
        "id": "r1",
        "status": status,
        "result": (
            {"type": "entities", "entities": entities, "show_as_cards": True}
            if status == "success"
            else None
        ),
        "missing_parameters": [],
        "error": None,
    }


def state(parameters: dict, entities: list, **extra) -> dict:
    return {
        "id": "r1",
        "request": {"tool": "search_products", "parameters": parameters},
        "outcome": outcome(entities),
        **extra,
    }


def retried_state(entities: list, status: str = "success") -> dict:
    """The state after the retry's call: parameters dropped, the first outcome saved."""
    return {
        **state({"product_name": "tv", "max_price": 300}, entities),
        "outcome": outcome(entities, status),
        "retries": 1,
        "dropped_parameters": ["sort"],
        "checked_outcome": outcome(SORTED),
    }


@pytest.fixture
def fake(monkeypatch):
    """The model says which titles are TVs."""

    async def matching(entities, match):
        return [e for e in entities if e["attributes"]["product_id"] in TVS]

    monkeypatch.setattr(module, "get_stream_writer", lambda: lambda event: None)
    monkeypatch.setattr(module, "matching", matching)


def test_the_check_never_calls_the_integration():
    """A retry goes back through api_call: the check itself has no way to call it."""
    assert "api_call" not in vars(module)
    assert "httpx.AsyncClient" not in open(module.__file__).read()


def run(node_state: dict) -> dict:
    return asyncio.run(module.check_results_node(node_state))


def references(update: dict) -> list[str]:
    return [e["reference"] for e in update["outcome"]["result"]["entities"]]


def test_enough_matches_are_kept_without_a_retry(fake):
    entities = [
        product("T1", "TV"),
        product("S1", "Sticker"),
        product("T4", "TV"),
        product("T5", "TV"),
    ]
    update = run(state(SORTED_TV, entities))
    assert references(update) == ["product_T1", "product_T4", "product_T5"]
    assert update["next_step"] == "done"
    assert "request" not in update
    assert "dropped_parameters" not in update["outcome"]


def test_too_few_matches_route_back_without_the_sort(fake):
    update = run(state(SORTED_TV, SORTED))
    assert update["next_step"] == "retry"
    assert update["request"]["parameters"] == {"product_name": "tv", "max_price": 300}
    assert update["retries"] == 1
    assert update["dropped_parameters"] == ["sort"]
    assert update["checked_outcome"]["result"]["entities"] == SORTED
    assert "outcome" not in update  # the retry's call sets it
    assert route_after_check_results({**state(SORTED_TV, SORTED), **update}) == "api_call"


def test_it_retries_once_only(fake, monkeypatch):
    monkeypatch.setattr(module, "MAX_RETRIES", 1)
    update = run(state(SORTED_TV, SORTED, retries=1, checked_outcome=outcome(SORTED)))
    assert update["next_step"] == "done"
    assert "request" not in update
    assert route_after_check_results({**state(SORTED_TV, SORTED), **update}) == "done"


def test_the_retry_keeps_its_matches_in_the_providers_order(fake):
    update = run(retried_state([dict(e) for e in RELEVANT]))
    assert update["next_step"] == "done"
    assert references(update) == ["product_T2", "product_T3"]
    assert update["outcome"]["dropped_parameters"] == ["sort"]


def test_a_retry_with_no_matches_keeps_its_results(fake, monkeypatch):
    async def none_match(entities, match):
        return []

    monkeypatch.setattr(module, "matching", none_match)
    update = run(retried_state(RELEVANT))
    assert len(update["outcome"]["result"]["entities"]) == len(RELEVANT)
    assert update["outcome"]["dropped_parameters"] == ["sort"]


@pytest.mark.parametrize("entities, status", [([], "success"), ([], "fail")])
def test_a_retry_that_finds_nothing_keeps_the_first_results(fake, entities, status):
    update = run(retried_state(entities, status))
    assert update["next_step"] == "done"
    assert update["outcome"]["result"]["entities"] == SORTED
    assert "dropped_parameters" not in update["outcome"]


def test_a_failing_check_keeps_the_search(fake, monkeypatch):
    async def fails(entities, match):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(module, "matching", fails)
    assert run(state(SORTED_TV, SORTED)) == {"next_step": "done"}


def test_only_a_sorted_search_is_checked():
    assert route_after_api_call(state({"product_name": "tv"}, SORTED)) == "done"
    assert route_after_api_call(state(SORTED_TV, SORTED)) == "check_results"
    assert route_after_api_call(state({"product_name": "tv", "sort": "x"}, [])) == "done"


def test_a_retrys_call_always_goes_back_to_the_check():
    assert route_after_api_call(retried_state([])) == "check_results"
    assert route_after_api_call(retried_state([], "fail")) == "check_results"


def test_the_tool_graph_calls_the_integration_again_once(monkeypatch):
    """The retry is a second api_call through the graph, not a call inside the check."""
    from app.agent.tool_graph import build_tool_graph

    calls: list[dict] = []

    class FakeClient:
        """Stands in for httpx.AsyncClient: a sorted search returns accessories."""

        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def request(self, method, url, params, **kwargs):
            calls.append(params)
            items = SORTED if "sort_by" in params else RELEVANT
            results = [
                {
                    "asin": e["attributes"]["product_id"],
                    "title": e["attributes"]["product_name"],
                    "extracted_price": e["attributes"]["price"],
                }
                for e in items
            ]
            body = {"organic_results": results}
            return httpx.Response(200, json=body, request=httpx.Request(method, url))

    async def matching(entities, match):
        return [e for e in entities if e["attributes"]["product_id"] in TVS]

    monkeypatch.setenv("SEARCHAPI_API_KEY", "test")
    monkeypatch.setattr(api_call.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(module, "matching", matching)
    graph = build_tool_graph()

    request = {"tool": "search_products", "parameters": SORTED_TV}
    final = asyncio.run(graph.ainvoke({"id": "r1", "request": request}))
    assert len(calls) == 2
    assert "sort_by" in calls[0] and "sort_by" not in calls[1]
    assert calls[1]["price_max"] == 300
    assert final["outcome"]["dropped_parameters"] == ["sort"]
    assert [e["attributes"]["product_id"] for e in final["outcome"]["result"]["entities"]] == [
        "T2",
        "T3",
    ]


def test_the_check_prompt_is_domain_general():
    for word in ("TV", "accessory", "Amazon", "product"):
        assert word.lower() not in RESULTS_CHECK_PROMPT.lower()


def test_the_config_rejects_a_parameter_the_integration_doesnt_send(monkeypatch):
    bad = AMAZON_PRODUCT_SEARCH.model_copy(
        update={
            "results_check": ResultsCheckConfig(
                drop_on_retry=["brand"],
                match_parameter="product_name",
            )
        }
    )
    others = [i for i in validator.INTEGRATIONS if i.code != bad.code]
    monkeypatch.setattr(validator, "INTEGRATIONS", [*others, bad])
    with pytest.raises(ValueError, match="brand"):
        validator.validate_config()
