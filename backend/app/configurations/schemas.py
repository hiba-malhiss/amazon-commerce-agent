from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

ParameterCode = Annotated[
    str,
    Field(description="Reference to ParameterConfig.code"),
]

ToolCode = Annotated[
    str,
    Field(description="Reference to ToolConfig.code"),
]

IntegrationCode = Annotated[
    str,
    Field(description="Reference to IntegrationConfig.code"),
]

EntityCode = Annotated[
    str,
    Field(description="Reference to EntityConfig.code"),
]


class ParameterConfig(BaseModel):
    code: str
    name: str
    type: Literal["string", "number", "boolean", "list", "object"]
    description: str
    # How the reply asks for this parameter when a request is missing it, instead of asking
    # for it by its description (e.g. an item's id: ask which item, never for the id itself)
    missing_question: str | None = None


class ToolConfig(BaseModel):
    code: str
    name: str
    description: str
    required_parameters: list[ParameterCode] = Field(default_factory=list)
    optional_parameters: list[ParameterCode] = Field(default_factory=list)
    integration_code: IntegrationCode | None = None


class IntegrationConfig(BaseModel):
    code: str
    name: str
    description: str


class EntityMappingConfig(BaseModel):
    entity_code: EntityCode
    # Path to the entities in the API response: a list, or one object (a details endpoint);
    # "" is the whole response
    collection_path: str
    # Entity parameter code -> API response field path
    field_mapping: dict[ParameterCode, str] = Field(default_factory=dict)
    # False: the entities reach the reply but aren't shown as numbered cards (e.g. a product's
    # reviews: information about a card, not a new result to pick from)
    show_as_cards: bool = True


class ResultsCheckConfig(BaseModel):
    """A check that a search's results are the kind of item asked for, run only when the
    search used one of `drop_on_retry` (e.g. a sort: sorting a broad keyword by price returns
    cheap accessories). With too few matches the search runs again without those parameters,
    since that's the only fix there is; the user's own limits (e.g. a price) stay."""

    drop_on_retry: list[ParameterCode] = Field(min_length=1)
    # The parameter that names what each result must be (e.g. the product name); each result
    # is checked by its entity's label (e.g. its title)
    match_parameter: ParameterCode
    # At least this many matching results keep the search as it is
    min_matches: int = Field(default=3, gt=0)


class AuthenticationConfig(BaseModel):
    type: Literal["none", "api_key", "basic"] = "none"

    # API key authentication
    key_name: str | None = None
    key_location: Literal["header", "query"] = "header"
    key_prefix: str = ""
    api_key_env: str | None = None

    # Basic authentication
    username_env: str | None = None
    password_env: str | None = None

    @model_validator(mode="after")
    def validate_auth(self) -> Self:
        if self.type == "api_key":
            if not self.key_name or not self.api_key_env:
                raise ValueError("API key authentication requires key_name and api_key_env")

        elif self.type == "basic":
            if not self.username_env or not self.password_env:
                raise ValueError("Basic authentication requires username_env and password_env")

        return self


# HTTP API integration
class APIIntegrationConfig(IntegrationConfig):
    type: Literal["api"] = "api"
    url: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    headers: dict[str, str] = Field(default_factory=dict)
    static_query_params: dict[str, str] = Field(default_factory=dict)
    query_params: dict[str, ParameterCode] = Field(default_factory=dict)
    payload: dict[str, ParameterCode] = Field(default_factory=dict)
    entity_mapping: EntityMappingConfig | None = None
    results_check: ResultsCheckConfig | None = None
    authentication: AuthenticationConfig = Field(default_factory=AuthenticationConfig)


class RAGIntegrationConfig(IntegrationConfig):
    type: Literal["rag"] = "rag"
    knowledge_base_code: str
    query_parameter: ParameterCode = "query"
    top_k: int = Field(default=5, gt=0)  # chunks fetched (the candidates, when reranking)
    relevance_threshold: float | None = None  # cosine similarity, 0 to 1
    # Optional rerank (a common search pipeline step): a cross-encoder scores each question-chunk
    # pair, which tells "answers it" from "same topic" far better than cosine. The best
    # `rerank_top_k` chunks reach the reply, each labelled "high" (at or above
    # `rerank_threshold`, 0 to 1) or "low" (HIGH/LOW score labels).
    rerank_model: str | None = None
    rerank_top_k: int = Field(default=5, gt=0)
    rerank_threshold: float | None = None


class EntityConfig(BaseModel):
    code: str
    name: str
    parameters: list[ParameterCode] = Field(default_factory=list)
    identifier_parameter: ParameterCode | None = None
    label_parameter: ParameterCode | None = None
    # What Understanding sees of an entity the user was shown, to tell which one they mean
    brief_parameters: list[ParameterCode] = Field(default_factory=list)


class KnowledgeBaseConfig(BaseModel):
    code: str
    name: str
    embedding_model: str = "text-embedding-3-small"
    max_chunk_tokens: int = Field(default=800, gt=0)
    # Sections smaller than this are joined with a neighbour (0 = never)
    min_chunk_tokens: int = Field(default=50, ge=0)
    # Sentences repeated at the start of the next chunk when a long paragraph is split
    chunk_overlap_sentences: int = Field(default=2, ge=0)

    @model_validator(mode="after")
    def validate_chunk_sizes(self) -> Self:
        if self.min_chunk_tokens >= self.max_chunk_tokens:
            raise ValueError("min_chunk_tokens must be smaller than max_chunk_tokens")
        return self
