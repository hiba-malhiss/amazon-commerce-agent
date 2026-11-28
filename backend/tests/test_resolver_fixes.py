"""Fixes found by a full conversation test (see replay_conversation.py):

- A policy question came with no query, so the agent asked the user for one: a document search
  without a query searches the user's question itself.
- "the second one" was sometimes taken from an older list of cards: only the newest list is
  numbered, so a place can only point there (older cards are still reachable by name).
"""

from app.agent.nodes.request_resolver import card_source, with_default_query
from app.agent.utils.entities import visible_briefs


# Inherited parameters are kept: a later follow-up may build on them
def test_other_parameters_are_left_as_they_are():
    inherited = {"product_name": "headphones", "max_price": 200, "product_id": "B0C3HCD34R"}
    assert with_default_query("product_reviews", inherited, "Any complaints?") == inherited


def test_a_document_search_without_a_query_searches_the_question():
    question = "How long does international shipping take?"
    assert with_default_query("search_policies", {}, question) == {"query": question}


def test_a_document_search_keeps_its_own_query():
    assert with_default_query("search_policies", {"query": "shipping time"}, "q") == {
        "query": "shipping time"
    }


def entity(reference: str, name: str) -> dict:
    return {
        "reference": reference,
        "position": 1,
        "entity_code": "product",
        "attributes": {"product_name": name},
    }


def card_list(*references: str) -> dict:
    return {"items": [{"reference": r, "request_id": "r1"} for r in references]}


def test_only_the_newest_list_is_numbered():
    entities = {r: entity(r, r.upper()) for r in ["old1", "old2", "new1", "new2"]}
    older, newest = card_list("old1", "old2"), card_list("new1", "new2")

    lists = visible_briefs([older, newest], entities)

    assert [card["number"] for card in lists[0]] == [1, 2]  # the newest list comes first
    assert [card["reference"] for card in lists[0]] == ["new1", "new2"]
    assert all("number" not in card for card in lists[1])  # older: by name only
    assert lists[1][0]["product_name"] == "OLD1"


# ---- The source request of a reference ----


PREVIOUS = {"search1": {"id": "search1", "status": "ready", "request": {}}}
FROM_CARD = {"product_A": "search1"}


def test_a_wrong_source_is_taken_from_the_card():
    assert card_source("made-up-id", ["product_A"], FROM_CARD, PREVIOUS) == "search1"


def test_a_missing_source_is_taken_from_the_card():
    assert card_source(None, ["product_A"], FROM_CARD, PREVIOUS) == "search1"


def test_a_known_source_is_kept():
    assert card_source("search1", ["product_B"], {"product_B": "other"}, PREVIOUS) == "search1"


def test_without_a_reference_nothing_changes():
    assert card_source("made-up-id", [], FROM_CARD, PREVIOUS) == "made-up-id"
