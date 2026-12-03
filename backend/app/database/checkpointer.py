from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.core.settings import settings


# Setup/open resources => yield (give it to caller) => clean up
@asynccontextmanager
async def postgres_checkpointer():
    database_url = settings.database_url.get_secret_value()
    async with AsyncPostgresSaver.from_conn_string(database_url) as saver:
        await saver.setup()  # Creates or prepares checkpoint tables.
        yield saver
