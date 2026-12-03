import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# The one place .env is read. Into the environment too: an integration's credential is read by
# the variable name its config gives (e.g. SEARCHAPI_API_KEY), so new ones need no new setting
load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )
    openai_api_key: SecretStr = Field(
        validation_alias="OPENAI_API_KEY",
        min_length=1,
    )
    # The same database: for LangGraph's checkpointer (psycopg) and for SQLAlchemy
    database_url: SecretStr = Field(validation_alias="DATABASE_URL", min_length=1)
    sqlalchemy_database_url: SecretStr = Field(
        validation_alias="SQLALCHEMY_DATABASE_URL", min_length=1
    )

    llm_model: str = "gpt-4.1-mini"
    # Understanding's own model. References by place are numbers code resolves, so the mini
    # model doesn't need to quote the user's words for them
    understand_llm_model: str = "gpt-4.1-mini"
    # The reply step's own model (each step can have its own): it must keep to exactly
    # what the results say (e.g. "one customer says", not "many"), which the mini model didn't
    respond_llm_model: str = "gpt-4.1"
    # Checks that a sorted search's results are the kind of item asked for (check_results)
    results_check_llm_model: str = "gpt-4.1-mini"
    llm_max_output_tokens: int = Field(default=1600, gt=0)
    llm_timeout_seconds: int = Field(default=30, gt=0)
    llm_max_retries: int = Field(default=2, ge=0)

    max_history_messages: int = Field(default=8, gt=0)
    max_history_tokens: int = Field(default=2500, gt=0)
    # Must fit the largest reply prompt: ~600 prompt + max_requests_per_turn results, the
    # largest being a product's reviews (~2,700 tokens: up to 8 reviews of 600 chars, by `cap`)
    # + the cards still on screen (max_cards_per_reply briefs, ~60 tokens each) + history
    # (max_history_tokens): 600 + 5 x 2,700 + 600 + 2,500 = ~17,200 tokens
    max_response_input_tokens: int = Field(default=18000, gt=0)
    # Must fit the largest Understanding prompt: ~1,000 base + recent requests + the visible
    # results (max_visible_entity_lists x max_cards_per_reply briefs, ~60 tokens each) +
    # history (max_history_tokens): ~6,000 tokens
    max_understanding_input_tokens: int = Field(default=16000, gt=0)
    max_recent_requests: int = Field(default=8, gt=0)
    # Lists of items the user was shown, kept for "the second one" and "the Sony one"
    max_visible_entity_lists: int = Field(default=3, gt=0)
    # Results shown as numbered cards under one reply; the rest aren't shown or sent to it
    max_cards_per_reply: int = Field(default=10, gt=0)

    max_requests_per_turn: int = Field(default=5, gt=0)
    max_parallel_tools: int = Field(default=3, gt=0)
    max_user_message_length: int = Field(default=4000, gt=0)
    # Limits for a public demo (0 = none): the user's messages per conversation, and all users'
    # messages per day (UTC), so a shared link can't use up the OpenAI and SearchAPI credit
    max_messages_per_thread: int = Field(default=0, ge=0)
    max_messages_per_day: int = Field(default=0, ge=0)

    # Knowledge base uploads: where files are kept, and the largest file accepted
    knowledge_storage_dir: Path = Path("storage/knowledge")
    max_upload_mb: int = Field(default=20, gt=0)
    # Uploading and deleting documents. Off on a public demo: the indexed documents stay
    # searchable, and no Redis or Celery worker is needed
    knowledge_base_writes: bool = True

    # The built frontend (npm run build), served by the API itself when set (e.g. in Docker)
    frontend_dist: Path | None = None

    # Redis from docker-compose: Celery's job queue (background indexing) and the live
    # document updates. A failed indexing is retried this many times, waiting longer each
    # time (up to 30s, 60s, 120s ...)
    redis_url: str = "redis://localhost:6379/0"
    indexing_max_retries: int = Field(default=3, ge=0)


settings = Settings()


def credential(name: str) -> str | None:
    """An integration's credential, by the environment variable its config names (e.g.
    SEARCHAPI_API_KEY): read here, after .env is loaded above."""
    return os.getenv(name)
