from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from langchain_core.messages import HumanMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.utils.entities import entity_label, numbered_cards
from app.conversations.models import Interaction, Message, Thread
from app.conversations.models.thread import TITLE_MAX_LENGTH
from app.conversations.repositories.interaction import InteractionRepository
from app.conversations.repositories.message import MessageRepository
from app.conversations.repositories.thread import ThreadRepository
from app.conversations.schemas.interaction import InteractionResponse
from app.conversations.schemas.message import (
    MessageBody,
    MessageContext,
    MessageResponse,
)
from app.core.settings import settings
from app.traces.repositories.trace import TraceRepository


class ConversationService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.threads = ThreadRepository(session)
        self.interactions = InteractionRepository(session)
        self.messages = MessageRepository(session)
        self.traces = TraceRepository(session)

    async def get_or_create_thread(
        self,
        thread_id: UUID | None = None,
    ) -> Thread:
        # Create a new thread if no ID is provided
        if thread_id is None:
            thread = await self.threads.create()
            await self.session.commit()
            return thread

        # Retrieve an existing thread
        thread = await self.threads.get_by_id(thread_id)

        if thread is None:
            raise ValueError(f"Thread '{thread_id}' not found")

        return thread

    async def create_interaction(
        self,
        thread_id: UUID,
        user_message: str,
    ) -> tuple[Interaction, Message]:
        # Create interaction and user message
        interaction = await self.interactions.create(thread_id)

        message = await self.messages.create(
            thread_id=thread_id,
            interaction_id=interaction.id,
            role="user",
            content=user_message,
        )

        # Persist the incoming message before graph execution
        await self.session.commit()

        return interaction, message

    async def process_message(
        self,
        graph: Any,
        message: str,
        thread_id: UUID | None = None,
        on_trace: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        on_prompt: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> InteractionResponse:
        # A demo's limits, checked before anything is saved or called
        await self.check_limits(thread_id)

        # Resolve or create conversation
        thread = await self.get_or_create_thread(thread_id)

        # The first message names the thread
        if thread.title is None:
            thread.title = thread_title(message)

        # Create interaction and persist user message
        interaction, user_message = await self.create_interaction(
            thread_id=thread.id,
            user_message=message,
        )

        # Restore conversation state using thread ID
        config = {
            "configurable": {
                "thread_id": str(thread.id),
            },
            "max_concurrency": settings.max_parallel_tools,
        }

        # Execute LangGraph. Nodes emit their own trace events with get_stream_writer()
        final_state = None
        trace_events: list[dict[str, Any]] = []
        prompt_events: list[dict[str, Any]] = []
        async for event in graph.astream(
            {
                "messages": [
                    HumanMessage(
                        content=message,
                        id=str(user_message.id),
                    )
                ]
            },
            config=config,
            stream_mode=["custom", "values"],
            version="v2",
            subgraphs=True,  # include events from the tool workflow's nodes
        ):
            # Subgraph states arrive too; only the top-level one is the final state
            if event["type"] == "values" and not event["ns"]:
                final_state = event["data"]

            elif event["type"] == "custom":
                data = {"interaction_id": str(interaction.id), **event["data"]}
                # Prompt events: {"kind": "prompt", "node", "prompt": <the system prompt>}
                if data.pop("kind", None) == "prompt":
                    prompt_events.append(data)
                    if on_prompt:
                        await on_prompt(data)
                # Trace events: {"node", "status": started | completed | failed, "data": {...}}
                else:
                    trace_events.append(data)
                    if on_trace:
                        await on_trace(data)

        if final_state is None:
            raise RuntimeError("No final state received")

        last_message = final_state["messages"][-1]
        reply = last_message.content

        # The results shown under the reply, numbered as the agent numbered them
        cards = [
            {
                "number": card["number"],
                "reference": card["entity"]["reference"],
                "entity_code": card["entity"]["entity_code"],
                "label": entity_label(card["entity"]),
                "attributes": card["entity"]["attributes"],
            }
            for card in numbered_cards(
                final_state.get("collected_outcomes", []), final_state.get("visible_entities", [])
            )
        ]
        assistant_message = await self.messages.create(
            thread_id=thread.id,
            interaction_id=interaction.id,
            role="assistant",
            content=reply,
            entities=cards,
        )

        # Persist the interaction's trace (events + prompts) for later debugging
        await self.traces.create(
            interaction_id=interaction.id,
            thread_id=thread.id,
            data={"events": trace_events, "prompts": prompt_events},
        )

        await self.session.commit()

        # Return interaction with the persisted user message
        return InteractionResponse(
            thread_id=thread.id,
            interaction_id=interaction.id,
            user_message=MessageResponse(
                context=MessageContext(
                    message_id=user_message.id,
                    interaction_id=interaction.id,
                    thread_id=thread.id,
                    role="user",
                ),
                body=MessageBody(
                    text=user_message.content,
                    entities=user_message.entities,
                ),
            ),
            assistant_message=MessageResponse(
                context=MessageContext(
                    message_id=assistant_message.id,
                    interaction_id=interaction.id,
                    thread_id=thread.id,
                    role="assistant",
                ),
                body=MessageBody(
                    text=assistant_message.content,
                    entities=assistant_message.entities,
                ),
            ),
        )

    async def check_limits(self, thread_id: UUID | None) -> None:
        """Raise (shown to the user) when the conversation or the day used up its messages."""
        per_thread = settings.max_messages_per_thread
        if per_thread and thread_id:
            if await self.interactions.count_in_thread(thread_id) >= per_thread:
                raise ValueError(
                    f"This demo allows {per_thread} messages per conversation. "
                    "Start a new conversation to keep going."
                )

        per_day = settings.max_messages_per_day
        if per_day:
            midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            if await self.interactions.count_since(midnight) >= per_day:
                raise ValueError(
                    "This demo has reached its message limit for today. Please come back tomorrow."
                )

    async def list_threads(self, limit: int, offset: int = 0) -> tuple[list[Thread], bool]:
        """One page of threads, newest first, and whether more pages exist."""
        threads = await self.threads.list(limit + 1, offset)
        return threads[:limit], len(threads) > limit

    async def get_thread_messages(
        self,
        thread_id: UUID,
    ) -> list[Message]:
        # Verify the conversation exists
        thread = await self.threads.get_by_id(thread_id)

        if thread is None:
            raise ValueError(f"Thread '{thread_id}' not found")

        return await self.messages.get_by_thread(thread_id)

    async def get_interaction_trace(self, interaction_id: UUID) -> dict[str, Any]:
        """The saved trace of one interaction (events + prompts), for the 'view events' button."""
        trace = await self.traces.get_by_interaction(interaction_id)
        if trace is None:
            raise ValueError(f"Trace for interaction '{interaction_id}' not found")
        return trace.data


def thread_title(message: str) -> str:
    """The user's first message as a title: trimmed, spaces collapsed, cut to the column size."""
    title = " ".join(message.split())
    return title if len(title) <= TITLE_MAX_LENGTH else title[: TITLE_MAX_LENGTH - 1].rstrip() + "…"
