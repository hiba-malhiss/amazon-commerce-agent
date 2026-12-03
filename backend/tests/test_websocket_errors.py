"""Regression tests for errors in the chat WebSocket (`conversations/websocket.py`).

ISSUE: only ValueError was caught while a message was processed. Anything else (a database
error, "No final state received") closed the socket, and the user got no error frame and no
reply. Now an unexpected error is logged and the user gets a generic error frame, without its
details; a ValueError (e.g. a demo limit) still shows its own message.
"""

from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.conversations import websocket as module


@asynccontextmanager
async def no_session():
    yield None


def client_with(monkeypatch, process_message) -> TestClient:
    class Service:
        def __init__(self, session):
            pass

    Service.process_message = process_message
    monkeypatch.setattr(module, "ConversationService", Service)
    monkeypatch.setattr(module, "AsyncSessionLocal", no_session)
    app = FastAPI()
    app.include_router(module.router)
    app.state.agent_graph = None
    return TestClient(app)


def send(client: TestClient) -> dict:
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"type": "message", "thread_id": None, "message": "hi"})
        return ws.receive_json()


def test_an_unexpected_error_still_answers_with_an_error_frame(monkeypatch):
    async def fails(self, **kwargs):
        raise RuntimeError("No final state received")

    frame = send(client_with(monkeypatch, fails))
    assert frame == {"type": "error", "message": module.UNEXPECTED_ERROR}
    assert "final state" not in frame["message"]  # internal details stay in the log


@pytest.mark.parametrize("message", ["This demo allows 20 messages per conversation."])
def test_a_value_error_shows_its_own_message(monkeypatch, message):
    async def limited(self, **kwargs):
        raise ValueError(message)

    assert send(client_with(monkeypatch, limited)) == {"type": "error", "message": message}


# ISSUE: if the client disconnected while a turn was streaming, the first failed send raised
# inside process_message: the user's message was saved but the reply and the trace were not.
# Now sending stops quietly once the client has gone, so the turn finishes and is saved.


class ClosedSocket:
    """A socket the client closed: every send raises, like Starlette's after a disconnect."""

    def __init__(self):
        self.attempts = 0

    async def send_json(self, data):
        self.attempts += 1
        raise module.WebSocketDisconnect(code=1001)


def test_sending_to_a_client_that_left_stops_quietly():
    import asyncio

    socket = ClosedSocket()
    sender = module.Sender(socket)

    async def stream():
        for _ in range(3):
            await sender.trace({"node": "understand"})
        await sender.prompt({"node": "respond"})
        await sender.send({"type": "interaction_completed"})

    asyncio.run(stream())  # no exception: the turn goes on and is saved
    assert sender.gone
    assert socket.attempts == 1  # gave up after the first failed send


def test_a_turn_finishes_when_the_client_leaves_mid_stream(monkeypatch):
    finished = {}

    async def streams_then_finishes(self, on_trace, on_prompt, **kwargs):
        await on_trace({"node": "understand"})  # the client may be gone by now
        finished["saved"] = True
        raise ValueError("stop here")  # ends the turn; its error frame is sent quietly

    client = client_with(monkeypatch, streams_then_finishes)
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json({"type": "message", "thread_id": None, "message": "hi"})
        ws.receive_json()
    assert finished == {"saved": True}
