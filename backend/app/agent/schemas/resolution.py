from typing import Literal, NotRequired, TypedDict

from app.agent.schemas.execution import MappedEntity, ParameterValue

type Relation = Literal["new", "follow_up", "ambiguous"]


class ExtractedParameterData(TypedDict):
    code: str
    operation: Literal["set", "remove"]
    value: ParameterValue | None


class UnderstoodRequestData(TypedDict):
    question: str
    tool: str
    reference_positions: list[int]  # places in the newest list the user points at ("#2")
    referenced_entities: list[str]  # visible results the user points at by name or pronoun
    reference_quote: str | None  # the user's words that point at them
    parameters: list[ExtractedParameterData]
    relation: Relation
    source_request_id: str | None


class ResolvedRequestData(TypedDict):
    question: str
    tool: str
    referenced_entities: list[str]  # the entities the user pointed at
    parameters: dict[str, ParameterValue]
    relation: Relation
    source_request_id: str | None


class ReadyRequest(TypedDict):
    id: str
    status: Literal["ready"]
    request: ResolvedRequestData
    # How it ended (set by collect when it's saved): a request that failed may run again
    outcome_status: NotRequired[str]


class ClarificationRequest(TypedDict):
    id: str
    status: Literal["needs_clarification"]
    error: str


type ResolvedRequest = ReadyRequest | ClarificationRequest


class VisibleEntity(TypedDict):
    reference: str
    request_id: str  # the request whose result it is


class VisibleEntityList(TypedDict):
    """The cards one reply showed the user, card 1 first."""

    items: list[VisibleEntity]


class DetailEntity(TypedDict):
    """One result for the reply that isn't shown as a card (e.g. a product's reviews)."""

    request_id: str
    entity: MappedEntity


class NumberedCard(TypedDict):
    """One result shown to the user as a numbered card this turn."""

    number: int
    request_id: str
    entity: MappedEntity


class RetrievedChunks(TypedDict):
    chunk_id: str
    content: str
    document_id: str
    filename: str
    page_start: int | None
    page_end: int | None
    section_title: str | None
    score: float  # cosine similarity to the query
    rerank_score: NotRequired[float]  # the cross-encoder's score (0 to 1), when reranked
    relevance: NotRequired[Literal["high", "low"]]  # from rerank_score: for the reply to weigh


class EntityResult(TypedDict):
    type: Literal["entities"]
    entities: list[MappedEntity]
    show_as_cards: NotRequired[bool]  # False: for the reply only, not numbered cards


class ChunkResult(TypedDict):
    type: Literal["chunks"]
    chunks: list[RetrievedChunks]


type OutcomeResult = EntityResult | ChunkResult


class RequestOutcome(TypedDict):
    id: str
    status: Literal["success", "no_relevant_results", "fail", "missing_info", "needs_clarification"]
    result: OutcomeResult | None
    missing_parameters: list[str]
    error: str | None
    status_code: NotRequired[int | None]  # HTTP status of the API call (set by api_call only)
    # Parameters a search ran again without, because its results were other items (check_results)
    dropped_parameters: NotRequired[list[str]]
