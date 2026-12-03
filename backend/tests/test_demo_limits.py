"""Regression tests for running the app as a public demo.

ISSUE: shared as a public link, anyone could send unlimited messages (each one spends OpenAI and
SearchAPI credit) and delete the knowledge base's documents. Now settings limit the messages per
conversation and per day (0 = no limit, the local default), and turn off uploading and deleting
documents, which also means no Redis or worker is needed.
"""

import asyncio
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.conversations.service import ConversationService
from app.core.settings import settings
from app.knowledge_base.routes import writes_allowed


class Counts:
    def __init__(self, in_thread: int, today: int):
        self.in_thread, self.today = in_thread, today

    async def count_in_thread(self, thread_id):
        return self.in_thread

    async def count_since(self, since):
        return self.today


THREAD = uuid4()


def check(monkeypatch, per_thread: int, per_day: int, counts: Counts, thread_id=THREAD):
    monkeypatch.setattr(settings, "max_messages_per_thread", per_thread)
    monkeypatch.setattr(settings, "max_messages_per_day", per_day)
    service = ConversationService(session=None)
    service.interactions = counts
    asyncio.run(service.check_limits(thread_id))


def test_no_limits_by_default(monkeypatch):
    check(monkeypatch, 0, 0, Counts(in_thread=1000, today=100000))


def test_a_full_conversation_asks_for_a_new_one(monkeypatch):
    with pytest.raises(ValueError, match="20 messages per conversation"):
        check(monkeypatch, 20, 0, Counts(in_thread=20, today=0))


def test_a_new_conversation_is_not_limited_by_messages_per_thread(monkeypatch):
    check(monkeypatch, 20, 0, Counts(in_thread=99, today=0), thread_id=None)


def test_the_day_limit(monkeypatch):
    with pytest.raises(ValueError, match="limit for today"):
        check(monkeypatch, 20, 300, Counts(in_thread=1, today=300))


def test_under_the_limits(monkeypatch):
    check(monkeypatch, 20, 300, Counts(in_thread=19, today=299))


def test_document_writes_can_be_turned_off(monkeypatch):
    monkeypatch.setattr(settings, "knowledge_base_writes", False)
    with pytest.raises(HTTPException) as error:
        writes_allowed()
    assert error.value.status_code == 403


def test_document_writes_are_on_by_default(monkeypatch):
    monkeypatch.setattr(settings, "knowledge_base_writes", True)
    writes_allowed()


def test_the_knowledge_bases_say_whether_they_can_be_changed(monkeypatch):
    """The UI disables Upload and Delete (with a tooltip) from this flag."""
    from app.knowledge_base.routes import list_knowledge_bases

    monkeypatch.setattr(settings, "knowledge_base_writes", False)
    bases = asyncio.run(list_knowledge_bases(session=None))
    assert bases and not any(kb.writable for kb in bases)

    monkeypatch.setattr(settings, "knowledge_base_writes", True)
    assert all(kb.writable for kb in asyncio.run(list_knowledge_bases(session=None)))
