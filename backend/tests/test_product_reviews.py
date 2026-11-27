"""The product reviews tool: SearchAPI.io's product response mapped to a `product_reviews`
entity, like any result, but not shown as a numbered card (`show_as_cards=False`): it's about a
card the user already sees. Long API text is capped, since it goes into the reply's prompt."""

from app.agent.nodes.api_call import map_entities
from app.agent.utils.entities import detail_entities, numbered_cards
from app.agent.utils.json_values import MAX_LIST_ITEMS, MAX_TEXT_CHARS, cap
from app.configurations.integrations.amazon_product_reviews import AMAZON_PRODUCT_REVIEWS

# The shape of SearchAPI.io's amazon_product response (trimmed)
RESPONSE = {
    "product": {
        "asin": "B0DZHR44J9",
        "title": "Bose QuietComfort Headphones",
        "rating": 4.5,
        "reviews": 23072,
        "reviews_histogram": {"5": {"reviews": 15000, "percentage": 65}},
    },
    "ai_summary": {
        "summary": "Customers find the noise cancellation excellent; some report mic issues.",
        "aspects": [{"name": "Reliability", "sentiment": "mixed", "negative_mentions": 300}],
    },
}


def reviews_entity(response: dict = RESPONSE) -> dict:
    [entity] = map_entities(response, AMAZON_PRODUCT_REVIEWS.entity_mapping)
    return entity


def test_the_whole_response_becomes_one_reviews_entity():
    entity = reviews_entity()
    assert entity["entity_code"] == "product_reviews"
    assert entity["reference"] == "product_reviews_B0DZHR44J9"
    attributes = entity["attributes"]
    assert attributes["product_name"] == "Bose QuietComfort Headphones"
    assert attributes["review_count"] == 23072
    assert attributes["customers_say"].startswith("Customers find the noise cancellation")
    assert attributes["review_aspects"][0]["name"] == "Reliability"


# Amazon doesn't always show its summary or individual reviews: those are None, not an error
def test_missing_review_fields_are_none():
    attributes = reviews_entity({"product": {"asin": "X1", "title": "X"}})["attributes"]
    assert attributes["customers_say"] is None
    assert attributes["review_samples"] is None


def outcome(entity: dict, show_as_cards: bool) -> dict:
    return {
        "id": "r1",
        "status": "success",
        "result": {"type": "entities", "entities": [entity], "show_as_cards": show_as_cards},
        "missing_parameters": [],
        "error": None,
    }


def test_reviews_are_not_numbered_cards():
    assert numbered_cards([outcome(reviews_entity(), show_as_cards=False)], []) == []


def test_reviews_are_details_for_the_reply():
    entity = reviews_entity()
    assert detail_entities([outcome(entity, show_as_cards=False)]) == [
        {"request_id": "r1", "entity": entity}
    ]


def test_other_results_still_are():
    product = {**reviews_entity(), "entity_code": "product", "reference": "product_B0DZHR44J9"}
    [card] = numbered_cards([outcome(product, show_as_cards=True)], [])
    assert card["number"] == 1
    assert detail_entities([outcome(product, show_as_cards=True)]) == []


def test_long_text_and_long_lists_are_capped():
    long_text = "a" * (MAX_TEXT_CHARS + 50)
    capped = cap({"samples": [{"text": long_text}] * (MAX_LIST_ITEMS + 5)})
    assert len(capped["samples"]) == MAX_LIST_ITEMS
    assert capped["samples"][0]["text"] == "a" * MAX_TEXT_CHARS + "…"
