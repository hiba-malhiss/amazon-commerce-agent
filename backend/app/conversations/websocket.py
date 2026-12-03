import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.conversations.schemas.websocket import WebSocketChatRequest
from app.conversations.service import ConversationService
from app.database.session import AsyncSessionLocal

logger = logging.getLogger(__name__)

router = APIRouter()

# What the user sees when something unexpected fails (the details go to the log only)
UNEXPECTED_ERROR = "Something went wrong while answering. Please try again."


class Sender:
    """Sends to the client until it has gone. Then it stops quietly, so a turn the client left
    in the middle still finishes and is saved (its reply shows when the user comes back)."""

    def __init__(self, websocket: WebSocket):
        self.websocket = websocket
        self.gone = False

    async def send(self, data: dict) -> None:
        if self.gone:
            return
        try:
            await self.websocket.send_json(data)
        except (WebSocketDisconnect, RuntimeError, OSError):
            self.gone = True  # closed by the client: nothing more to send

    async def trace(self, event: dict) -> None:
        await self.send({"type": "trace", "data": event})

    async def prompt(self, event: dict) -> None:
        await self.send({"type": "prompt", "data": event})


@router.websocket("/ws/chat")
async def chat_websocket(websocket: WebSocket) -> None:
    await websocket.accept()

    try:
        while True:
            # Receive and validate the user message
            payload = await websocket.receive_json()

            try:
                body = WebSocketChatRequest.model_validate(payload)
            except ValidationError as exc:
                await websocket.send_json(
                    {
                        "type": "error",
                        "message": "Invalid message format",
                        "details": exc.errors(
                            include_context=False,
                            include_input=False,
                        ),  # exclude user message from err
                    }
                )
                continue

            # Process one interaction
            sender = Sender(websocket)
            async with AsyncSessionLocal() as session:
                service = ConversationService(session)

                try:
                    result = await service.process_message(
                        graph=websocket.app.state.agent_graph,
                        message=body.message,
                        thread_id=body.thread_id,
                        on_trace=sender.trace,
                        on_prompt=sender.prompt,
                    )

                    await sender.send(
                        {"type": "interaction_completed", "data": result.model_dump(mode="json")}
                    )

                except ValueError as exc:
                    await sender.send({"type": "error", "message": str(exc)})
                except Exception:
                    # Anything else (a database error, no final state, ...) still answers the
                    # user with an error frame, instead of closing the socket silently
                    logger.exception("Failed to process a chat message")
                    await sender.send({"type": "error", "message": UNEXPECTED_ERROR})

    except WebSocketDisconnect:
        pass
