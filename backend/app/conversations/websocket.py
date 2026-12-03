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
            async with AsyncSessionLocal() as session:
                service = ConversationService(session)

                try:

                    async def send_trace(event: dict) -> None:
                        await websocket.send_json(
                            {
                                "type": "trace",
                                "data": event,
                            }
                        )

                    async def send_prompt(event: dict) -> None:
                        await websocket.send_json({"type": "prompt", "data": event})

                    result = await service.process_message(
                        graph=websocket.app.state.agent_graph,
                        message=body.message,
                        thread_id=body.thread_id,
                        on_trace=send_trace,
                        on_prompt=send_prompt,
                    )

                    await websocket.send_json(
                        {
                            "type": "interaction_completed",
                            "data": result.model_dump(mode="json"),
                        }
                    )

                except ValueError as exc:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "message": str(exc),
                        }
                    )
                except WebSocketDisconnect:
                    raise
                except Exception:
                    # Anything else (a database error, no final state, ...) still answers the
                    # user with an error frame, instead of closing the socket silently
                    logger.exception("Failed to process a chat message")
                    await websocket.send_json({"type": "error", "message": UNEXPECTED_ERROR})

    except WebSocketDisconnect:
        pass
