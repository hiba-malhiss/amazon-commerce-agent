"""Regression test for the order of the thread list.

ISSUE: threads were listed by when they were created, so a conversation the user had just
continued stayed far down the list. Now the most recently active come first: by the newest
message (interaction) of each thread, or its creation time when it has none yet.
"""

import asyncio

from sqlalchemy.dialects import postgresql

from app.conversations.repositories.thread import ThreadRepository


def test_threads_are_listed_by_their_latest_activity():
    seen = {}

    class Session:
        async def execute(self, query):
            seen["sql"] = str(query.compile(dialect=postgresql.dialect()))

            class Result:
                def scalars(self):
                    return self

                def all(self):
                    return []

            return Result()

    asyncio.run(ThreadRepository(Session()).list(limit=20))
    order = seen["sql"].split("ORDER BY", 1)[1]
    assert "coalesce" in order and "max(interactions.created_at)" in order
    assert order.index("coalesce") < order.index("threads.id")
