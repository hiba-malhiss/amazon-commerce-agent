import operator
from typing import Annotated, Literal, NotRequired, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph import MessagesState
from langgraph.types import Overwrite

from app.agent.schemas.execution import MappedEntity
from app.agent.schemas.resolution import (
    ReadyRequest,
    RequestOutcome,
    ResolvedRequest,
    ResolvedRequestData,
    UnderstoodRequestData,
    VisibleEntityList,
)


class AgentState(MessagesState):
    # Persistent across messages
    entities: dict[str, MappedEntity]  # previously retrieved products, by reference
    recent_requests: list[ReadyRequest]  # resolved requests, for follow-ups
    visible_entities: list[VisibleEntityList]  # what the latest replies showed, in the order shown

    # Current message only (reset by `understand`)
    requests: list[UnderstoodRequestData]  # raw requests from Understanding
    resolved_requests: list[ResolvedRequest]  # after parameter merging
    outcomes: Annotated[list[RequestOutcome], operator.add]  # one per parallel branch
    collected_outcomes: list[RequestOutcome]  # outcomes in request order
    out_of_scope: bool  # the message asks for something no tool can do
    out_of_scope_reason: str | None  # what can't be done, from Understanding


class AgentStateUpdate(TypedDict, total=False):
    """What any main-graph node may return: a partial AgentState."""

    messages: list[AnyMessage]
    entities: dict[str, MappedEntity]
    recent_requests: list[ReadyRequest]
    visible_entities: list[VisibleEntityList]
    requests: list[UnderstoodRequestData]
    resolved_requests: list[ResolvedRequest]
    # list → appended (operator.add); Overwrite → replaced, used to reset each message
    outcomes: list[RequestOutcome] | Overwrite
    collected_outcomes: list[RequestOutcome]
    out_of_scope: bool
    out_of_scope_reason: str | None


# params_check decides missing / ready ("integration"); routing picks the integration node.
# check_results decides "retry" (back to the integration) or "done"
type ToolStep = Literal["integration", "missing_info", "fail", "retry", "done"]


class ToolRequestState(TypedDict):
    id: str
    request: ResolvedRequestData
    missing_parameters: NotRequired[list[str]]
    next_step: NotRequired[ToolStep]
    error: NotRequired[str]
    outcome: NotRequired[RequestOutcome]
    retries: NotRequired[int]  # integration calls run again by check_results
    dropped_parameters: NotRequired[list[str]]  # what the retry ran without
    checked_outcome: NotRequired[RequestOutcome]  # the first call's outcome, before a retry


class ToolRequestUpdate(TypedDict, total=False):
    """What any tool-workflow node may return: a partial ToolRequestState."""

    request: ResolvedRequestData
    missing_parameters: list[str]
    next_step: ToolStep
    error: str
    outcome: RequestOutcome
    retries: int
    dropped_parameters: list[str]
    checked_outcome: RequestOutcome
