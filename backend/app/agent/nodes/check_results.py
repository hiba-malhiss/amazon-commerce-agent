"""Check that search results match the requested item.

If too few results match, retry without optional parameters.
Keep the provider's order and fall back to the original results
if the retry fails or returns nothing.
"""

import time

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.config import get_stream_writer
from pydantic import BaseModel

from app.agent.prompts.results_check import RESULTS_CHECK_PROMPT
from app.agent.schemas.execution import MappedEntity
from app.agent.state import ToolRequestState, ToolRequestUpdate
from app.agent.utils.entities import entity_label
from app.agent.utils.prompts import emit_prompt
from app.agent.utils.timing import elapsed_ms
from app.configurations.integrations.registry import tool_integration
from app.configurations.schemas import APIIntegrationConfig
from app.llm.client import results_check_llm_client

MAX_RETRIES = 1


class MatchingResults(BaseModel):
    matching_numbers: list[int]


async def check_results_node(state: ToolRequestState) -> ToolRequestUpdate:
    done = {"next_step": "done"}
    integration = tool_integration(state["request"]["tool"])

    if not isinstance(integration, APIIntegrationConfig):
        return done

    check = integration.results_check
    if check is None:
        return done

    parameters = state["request"]["parameters"]
    match = str(parameters.get(check.match_parameter, ""))
    retries = state.get("retries", 0)
    outcome = state["outcome"]
    dropped = [key for key in check.drop_on_retry if parameters.get(key) is not None]

    if not retries and not dropped:
        return done

    writer = get_stream_writer()
    started = time.perf_counter()

    def log(status: str, **data):
        writer(
            {
                "node": "check_results",
                "status": status,
                "data": {
                    "request_id": state["id"],
                    "match": match,
                    "retry": retries,
                    "duration_ms": elapsed_ms(started),
                    **data,
                },
            }
        )

    log("started")

    entities = (outcome.get("result") or {}).get("entities") or []

    if outcome["status"] != "success" or not entities:
        log("completed", matches=0)
        return {
            **done,
            "outcome": state.get("checked_outcome") or outcome,
        }

    try:
        kept = await matching(entities, match)
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
        log("failed", error=str(error))
        return done

    if not retries and retries < MAX_RETRIES and len(kept) < check.min_matches and dropped:
        log("completed", matches=len(kept), retrying_without=dropped)

        return {
            "next_step": "retry",
            "request": {
                **state["request"],
                "parameters": {k: v for k, v in parameters.items() if k not in dropped},
            },
            "retries": retries + 1,
            "dropped_parameters": dropped,
            "checked_outcome": outcome,
        }

    if retries:
        kept = kept or entities

    log("completed", matches=len(kept))

    updated = {
        **outcome,
        "result": {**outcome["result"], "entities": kept},
    }

    if retries and state.get("dropped_parameters"):
        updated["dropped_parameters"] = state["dropped_parameters"]

    return {**done, "outcome": updated}


async def matching(entities: list[MappedEntity], match: str) -> list[MappedEntity]:
    """Return matching entities in their original order."""
    if not entities:
        return []

    titles = "\n".join(f"{n}. {entity_label(entity)}" for n, entity in enumerate(entities, start=1))

    messages = [
        SystemMessage(content=RESULTS_CHECK_PROMPT.format(match=match)),
        HumanMessage(content=titles),
    ]

    emit_prompt("check_results", messages)
    result = await results_check_llm_client.structured_completion(messages, MatchingResults)

    numbers = set(result.matching_numbers)
    return [entity for n, entity in enumerate(entities, start=1) if n in numbers]
