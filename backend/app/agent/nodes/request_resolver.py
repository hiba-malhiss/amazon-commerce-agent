from uuid import uuid4

from langgraph.config import get_stream_writer

from app.agent.schemas.execution import MappedEntity, ParameterValue
from app.agent.schemas.resolution import (
    ReadyRequest,
    ResolvedRequest,
    ResolvedRequestData,
)
from app.agent.state import AgentState, AgentStateUpdate
from app.agent.utils.entities import entity_label, merge_references
from app.agent.utils.references import check_references
from app.configurations.entities.registry import ENTITIES
from app.configurations.integrations.registry import tool_integration
from app.configurations.schemas import RAGIntegrationConfig
from app.configurations.tools.registry import TOOLS_BY_CODE
from app.core.settings import settings

# Parameters that identify a shown item (e.g. product_id): only a referenced card supplies them
IDENTIFIER_PARAMETERS = {
    entity.identifier_parameter for entity in ENTITIES if entity.identifier_parameter
}


# validate and merge the follow up requests & add request id
def request_resolver_node(state: AgentState) -> AgentStateUpdate:
    writer = get_stream_writer()
    writer({"node": "request_resolver", "status": "started", "data": {}})

    # Previous requests, by id (read only: collect saves the history)
    previous_by_id: dict[str, ReadyRequest] = {
        item["id"]: item for item in state.get("recent_requests", [])
    }

    entities = state.get("entities", {})
    message = str(state["messages"][-1].content)
    label_by_reference = {
        card["reference"]: entity_label(entities[card["reference"]])
        for card_list in state.get("visible_entities", [])
        for card in card_list["items"]
        if card["reference"] in entities
    }
    # The request that returned each card: a reference's own source, whatever the model says
    request_by_reference = {
        card["reference"]: card["request_id"]
        for card_list in state.get("visible_entities", [])
        for card in card_list["items"]
    }

    resolved_requests: list[ResolvedRequest] = []
    # Counted after splitting: "the first six" is one request from the model but six calls
    requests = one_request_per_position(state.get("requests", []))

    # Check request limit
    limit = settings.max_requests_per_turn
    if len(requests) > limit:
        writer(
            {
                "node": "request_resolver",
                "status": "failed",
                "data": {"error": "Too many requests", "requests": len(requests)},
            }
        )
        question = f"I can look at up to {limit} items at a time. Which ones should I start with?"
        return {
            "resolved_requests": [
                {"id": uuid4().hex, "status": "needs_clarification", "error": question}
            ]
        }

    lists = state.get("visible_entities", [])
    newest = [card["reference"] for card in lists[-1]["items"]] if lists else []

    for request in requests:
        request_id = uuid4().hex

        # A place ("the second one") is a number in the newest list: code finds the card, so
        # the model's words don't need checking (positions are entity indices)
        if request.get("reference_positions"):
            question = place_question(request["reference_positions"], newest)
            if question:
                resolved_requests.append(
                    {"id": request_id, "status": "needs_clarification", "error": question}
                )
                continue
            references = cards_at(request["reference_positions"], newest)
            request = {**request, "referenced_entities": references}

        source_id = card_source(
            request["source_request_id"],
            request["referenced_entities"],
            request_by_reference,
            previous_by_id,
        )

        # The results the user pointed at by name or pronoun must be backed by their own words
        question = (
            None
            if request.get("reference_positions")
            else check_references(request, label_by_reference, message)
        )
        if question:
            resolved_requests.append(
                {"id": request_id, "status": "needs_clarification", "error": question}
            )
            continue

        # Find the referenced previous request
        previous = previous_by_id.get(source_id) if source_id else None

        if (
            request["relation"] == "ambiguous"
            or (source_id and previous is None)
            or (request["relation"] == "follow_up" and previous is None)
        ):
            resolved_requests.append(
                {
                    "id": request_id,
                    "status": "needs_clarification",
                    "error": "Which previous request do you mean?",
                }
            )
            continue

        # Inherit previous parameters
        parameters: dict[str, ParameterValue] = (
            dict(previous["request"]["parameters"]) if previous else {}
        )

        # Apply parameter changes. An item's identifier the model wrote itself is a guess (an
        # empty one reached the API): only a referenced card supplies it, below
        for param in request["parameters"]:
            if param["operation"] == "set" and param["code"] in IDENTIFIER_PARAMETERS:
                continue
            if param["operation"] == "set":
                parameters[param["code"]] = param["value"]

            elif param["operation"] == "remove":
                parameters.pop(param["code"], None)

        # The referenced entity's own values (e.g. its id) are facts: they replace any guess
        parameters.update(
            fill_tool_parameter_from_entity(
                request["tool"], request["referenced_entities"], entities
            )
        )
        parameters = with_default_query(request["tool"], parameters, request["question"])

        # Inherit previous entity references and add the new ones
        referenced_entities = merge_references(
            previous["request"].get("referenced_entities", []) if previous else [],
            request["referenced_entities"],
        )

        # Build resolved request
        resolved: ResolvedRequestData = {
            "question": request["question"],
            "tool": request["tool"],
            "referenced_entities": referenced_entities,
            "parameters": parameters,
            "relation": request["relation"],
            "source_request_id": source_id,
        }

        # The same request again ("?", "yes please" with nothing offered) has nothing new to
        # fetch: its results are already on screen. Dropped, so a turn left with no request
        # goes to the general dialogue. A request that failed last time still runs again.
        if is_repeat(resolved, state.get("recent_requests", [])):
            continue

        ready_request: ReadyRequest = {
            "id": request_id,
            "status": "ready",
            "request": resolved,
        }

        resolved_requests.append(ready_request)

        # A later request in this same message may follow up on this one
        previous_by_id[request_id] = ready_request

    writer(
        {
            "node": "request_resolver",
            "status": "completed",
            "data": {"requests": resolved_requests},
        }
    )

    return {"resolved_requests": resolved_requests}


def is_repeat(request: ResolvedRequestData, recent_requests: list[ReadyRequest]) -> bool:
    """The same tool, parameters and items as that tool's newest request, which succeeded."""
    same_tool = [item for item in recent_requests if item["request"]["tool"] == request["tool"]]
    if not same_tool:
        return False

    newest = same_tool[-1]
    return (
        newest.get("outcome_status") == "success"
        and newest["request"]["parameters"] == request["parameters"]
        and set(newest["request"].get("referenced_entities", []))
        == set(request["referenced_entities"])
    )


def one_request_per_position(requests: list) -> list:
    """A request pointing at several places ("compare the first two" as [1, 2]) becomes one
    request per place: a tool takes one entity's id, so each needs its own request."""
    split = []
    for request in requests:
        positions = request.get("reference_positions") or []
        if len(positions) > 1:
            split += [{**request, "reference_positions": [position]} for position in positions]
        else:
            split.append(request)
    return split


def place_question(positions: list[int], newest: list[str]) -> str | None:
    """A place that isn't on screen ("the 2nd one" with no results, "the 15th" of 10) is asked
    about, instead of being dropped and the request run without its item."""
    if not newest:
        return "There are no results on screen yet. Which item do you mean?"
    if any(not 1 <= position <= len(newest) for position in positions):
        return f"There are only {len(newest)} results on screen. Which one do you mean?"
    return None


def cards_at(positions: list[int], newest: list[str]) -> list[str]:
    """The references at these places of the newest list (1 = first); place_question has
    already asked about any place not in it."""
    return [newest[position - 1] for position in positions if 1 <= position <= len(newest)]


def card_source(
    source_id: str | None,
    references: list[str],
    request_by_reference: dict[str, str],
    previous_by_id: dict[str, ReadyRequest],
) -> str | None:
    """The previous request a request follows. When it points at a card but names no known
    request, the source is the request that returned that card: the card records it, so the
    model's guess isn't needed (a wrong id made the agent ask "Which previous request?")."""
    if source_id in previous_by_id or not references:
        return source_id
    from_card = request_by_reference.get(references[0])
    return from_card if from_card in previous_by_id else source_id


def with_default_query(
    tool_code: str, parameters: dict[str, ParameterValue], question: str
) -> dict[str, ParameterValue]:
    """A document search with no query searches the user's question itself, instead of asking
    for one. Every other parameter stays as it is, inherited ones included: a later follow-up
    may build on them (the integration only sends the ones it maps)."""
    integration = tool_integration(tool_code)
    if isinstance(integration, RAGIntegrationConfig) and not parameters.get(
        integration.query_parameter
    ):
        return {**parameters, integration.query_parameter: question}
    return parameters


def fill_tool_parameter_from_entity(
    tool_code: str, references: list[str], entities: dict[str, MappedEntity]
) -> dict[str, ParameterValue]:
    """The tool's parameters the referenced entity has as attributes (e.g. product_id).

    Only for one entity: Understanding makes one request per entity when a tool takes one.
    """
    tool = TOOLS_BY_CODE.get(tool_code)
    if tool is None or len(references) != 1 or references[0] not in entities:
        return {}
    attributes = entities[references[0]]["attributes"]
    return {
        code: attributes[code]
        for code in [*tool.required_parameters, *tool.optional_parameters]
        if isinstance(attributes.get(code), str | int | float | bool)
    }
