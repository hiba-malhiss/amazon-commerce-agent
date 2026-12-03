"""Regression tests for the cards of a message with two searches (`numbered_cards`).

ISSUE: "a chair and a laptop stand under $150" ran both searches, but the cards were filled in
request order up to max_cards_per_reply: the chairs (48 results) took all 10, the laptop stands
got none, and the reply only spoke of chairs. Now the cards are shared between the requests,
each one's results kept together in the provider's order, and a request with fewer results than
its share leaves the rest to the others.
"""

from app.agent.utils.entities import fair_shares, numbered_cards
from app.core.settings import settings


def search(request_id: str, prefix: str, count: int) -> dict:
    return {
        "id": request_id,
        "status": "success",
        "result": {
            "type": "entities",
            "show_as_cards": True,
            "entities": [
                {
                    "reference": f"product_{prefix}{n}",
                    "position": n,
                    "entity_code": "product",
                    "attributes": {"product_id": f"{prefix}{n}"},
                }
                for n in range(1, count + 1)
            ],
        },
        "missing_parameters": [],
        "error": None,
    }


def shown(outcomes: list[dict]) -> list[str]:
    return [card["entity"]["reference"] for card in numbered_cards(outcomes, [])]


def test_two_searches_share_the_cards():
    cards = shown([search("chairs", "C", 48), search("stands", "S", 16)])
    half = settings.max_cards_per_reply // 2
    assert cards == [f"product_C{n}" for n in range(1, half + 1)] + [
        f"product_S{n}" for n in range(1, half + 1)
    ]


def test_a_small_search_leaves_its_share_to_the_other():
    cards = shown([search("chairs", "C", 48), search("stands", "S", 2)])
    assert cards[-2:] == ["product_S1", "product_S2"]
    assert len(cards) == settings.max_cards_per_reply


def test_one_search_still_fills_the_cards():
    assert len(shown([search("chairs", "C", 48)])) == settings.max_cards_per_reply


def test_cards_are_numbered_in_order():
    cards = numbered_cards([search("chairs", "C", 48), search("stands", "S", 16)], [])
    assert [card["number"] for card in cards] == list(range(1, len(cards) + 1))


def test_fair_shares():
    assert fair_shares([48, 16], 10) == [5, 5]
    assert fair_shares([48, 2], 10) == [8, 2]
    assert fair_shares([48, 16, 20], 10) == [4, 3, 3]
    assert fair_shares([3], 10) == [3]
    assert fair_shares([], 10) == []
