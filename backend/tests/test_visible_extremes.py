"""Regression tests for the highest and lowest of the visible cards (`visible_extremes`).

ISSUE: "which one is the best rated?" named a 4.5-star card when a 4.6 was on screen: the reply
compared about 20 ratings by eye. Code now supplies, for each number the cards show, the highest
and lowest value and the cards that have it, and the reply takes them from there.
"""

from app.agent.utils.entities import visible_extremes


def card(number: int, price, rating) -> dict:
    return {"number": number, "product_name": f"Item {number}", "price": price, "rating": rating}


def test_the_highest_and_lowest_of_each_number():
    cards = [card(1, 30, 4.5), card(2, 10, 4.6), card(3, 20, 4.2)]
    extremes = visible_extremes(cards)
    assert extremes["rating"]["highest"] == {"value": 4.6, "numbers": [2]}
    assert extremes["price"]["lowest"] == {"value": 10, "numbers": [2]}
    assert extremes["price"]["highest"] == {"value": 30, "numbers": [1]}


def test_ties_are_all_named():
    extremes = visible_extremes([card(1, 10, 4.6), card(2, 10, 4.6)])
    assert extremes["rating"]["highest"]["numbers"] == [1, 2]
    assert extremes["price"]["lowest"]["numbers"] == [1, 2]


def test_a_card_without_a_value_is_left_out():
    extremes = visible_extremes([card(1, None, 4.0), card(2, 5, None)])
    assert extremes["price"]["lowest"] == {"value": 5, "numbers": [2]}
    assert extremes["rating"]["highest"] == {"value": 4.0, "numbers": [1]}


def test_text_and_card_numbers_are_not_ranked():
    extremes = visible_extremes([card(1, 10, 4.0), card(2, 20, 4.1)])
    assert set(extremes) == {"price", "rating"}


def test_no_cards_no_extremes():
    assert visible_extremes([]) == {}
