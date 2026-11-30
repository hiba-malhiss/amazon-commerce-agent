from collections.abc import Iterable

from pydantic import JsonValue

from app.agent.schemas.execution import MappedEntity
from app.agent.schemas.resolution import (
    DetailEntity,
    NumberedCard,
    ReadyRequest,
    RequestOutcome,
    VisibleEntityList,
)
from app.configurations.entities.registry import ENTITIES_BY_CODE
from app.core.settings import settings

# Long text (e.g. a product's title) is cut to this in a brief
MAX_BRIEF_TEXT = 80


def merge_references(previous: list[str], new: list[str]) -> list[str]:
    """Previous references first, then the new ones; each reference once, order kept."""
    # dict.fromkeys works as a set that keeps the order
    return list(dict.fromkeys([*previous, *new]))


def entities_in_use(
    requests: Iterable[ReadyRequest],
    visible_entities: Iterable[VisibleEntityList],
    stored: dict[str, MappedEntity],
) -> dict[str, MappedEntity]:
    """The stored entities still needed: what requests referred to and what the kept
    card lists show. Order kept, each once."""
    referenced = [
        reference
        for request in requests
        for reference in request["request"].get("referenced_entities", [])
    ]
    shown = [card["reference"] for card_list in visible_entities for card in card_list["items"]]
    return {
        reference: stored[reference]
        for reference in dict.fromkeys([*referenced, *shown])
        if reference in stored
    }


def entity_label(entity: MappedEntity) -> str:
    """How the user knows the entity: its config's label attribute, else its reference."""
    config = ENTITIES_BY_CODE.get(entity["entity_code"])
    value = (
        entity["attributes"].get(config.label_parameter)
        if config and config.label_parameter
        else None
    )
    return str(value).strip() if value not in (None, "") else entity["reference"]


def detail_entities(outcomes: Iterable[RequestOutcome]) -> list[DetailEntity]:
    """This turn's results that aren't shown as cards (show_as_cards=False, e.g. a product's
    reviews): for the reply only, next to the numbered cards."""
    details: list[DetailEntity] = []
    for outcome in outcomes:
        result = outcome["result"]
        if outcome["status"] != "success" or not result or result["type"] != "entities":
            continue
        if result.get("show_as_cards", True):  # cards: see numbered_cards
            continue
        details += [
            {"request_id": outcome["id"], "entity": entity} for entity in result["entities"]
        ]
    return details


def numbered_cards(
    outcomes: Iterable[RequestOutcome], visible_entities: Iterable[VisibleEntityList]
) -> list[NumberedCard]:
    """This turn's results as the user sees them: one numbered row of cards.

    Successful requests in order, each one's results in the API's order, each entity once,
    up to max_cards_per_reply. When every card is already on screen (e.g. one product's
    details, a comparison), each keeps the number it has there, so "the fifth one" keeps
    meaning the same product. collect saves them, respond answers by them, and the
    service stores them for the UI.
    """
    cards: dict[str, NumberedCard] = {}  # by reference, so each entity gets one card
    for outcome in outcomes:
        # Only entity results become cards; chunks never do
        result = outcome["result"]
        if outcome["status"] != "success" or not result or result["type"] != "entities":
            continue
        if not result.get("show_as_cards", True):  # e.g. reviews: for the reply only
            continue
        for entity in result["entities"]:
            if len(cards) == settings.max_cards_per_reply:
                break
            cards.setdefault(
                entity["reference"],
                {"number": len(cards) + 1, "request_id": outcome["id"], "entity": entity},
            )

    # Each visible product's number in the newest list that shows it
    visible_number = {
        card["reference"]: number
        for card_list in visible_entities
        for number, card in enumerate(card_list["items"], start=1)
    }
    if cards and all(reference in visible_number for reference in cards):
        return [{**card, "number": visible_number[ref]} for ref, card in cards.items()]
    return list(cards.values())


def visible_briefs(
    visible_entities: Iterable[VisibleEntityList], entities: dict[str, MappedEntity]
) -> list[list[dict[str, JsonValue]]]:
    """The cards the user can still point at, as Understanding sees them: one list per
    reply (newest first), each card with its reference, request and the entity's
    brief_parameters. Only the newest list has numbers: a place ("the second one") always
    means the newest list, so an older list can't be picked by number by mistake; its cards
    can still be pointed at by name."""
    return [
        [
            {
                "reference": card["reference"],
                **({"number": number} if newest else {}),
                "request_id": card["request_id"],
                **entity_brief(entities[card["reference"]]),
            }
            for number, card in enumerate(card_list["items"], start=1)
            if card["reference"] in entities
        ]
        for newest, card_list in (
            (index == 0, card_list)
            for index, card_list in enumerate(reversed(list(visible_entities)))
        )
    ]


def entity_brief(entity: MappedEntity) -> dict[str, JsonValue]:
    """The entity's brief_parameters (from its config), long text cut short."""
    config = ENTITIES_BY_CODE.get(entity["entity_code"])
    brief = (
        {code: entity["attributes"].get(code) for code in config.brief_parameters} if config else {}
    )
    return {
        code: value[:MAX_BRIEF_TEXT] if isinstance(value, str) else value
        for code, value in brief.items()
        if value is not None
    }


def visible_extremes(cards: list[dict[str, JsonValue]]) -> dict[str, dict]:
    """For each number the visible cards show (e.g. a price, a rating): the highest and lowest
    value and the cards that have it. Code supplies it, so the reply doesn't compare a long
    list by eye. Cards without a value are left out."""
    extremes: dict[str, dict] = {}
    codes = dict.fromkeys(code for card in cards for code in card if code != "number")
    for code in codes:
        values = {
            card["number"]: card[code]
            for card in cards
            if isinstance(card.get(code), int | float) and not isinstance(card.get(code), bool)
        }
        if not values:
            continue

        extremes[code] = {
            "highest": cards_with(values, max(values.values())),
            "lowest": cards_with(values, min(values.values())),
        }
    return extremes


def cards_with(values: dict[int, float], value: float) -> dict:
    """The value and the numbers of the cards that have it."""
    return {"value": value, "numbers": [n for n, v in values.items() if v == value]}
