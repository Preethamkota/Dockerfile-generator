
import logging
from contextlib import contextmanager
from typing import Iterator

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import Settings


logger = logging.getLogger(__name__)


class PersistenceError(Exception):
    """The database is unavailable or misconfigured."""


class Persistence:
    """
    Graph checkpointer plus the connection pool shared with the
    project repository. Created once per process.
    """

    def __init__(self, checkpointer: BaseCheckpointSaver, pool=None):
        self.checkpointer = checkpointer
        self.pool = pool

    @property
    def backend(self) -> str:
        return "postgres" if self.pool is not None else "memory"


def _open_pool(settings: Settings):

    import psycopg
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool, PoolTimeout

    if settings.DATABASE_URL is None or not settings.DATABASE_URL.get_secret_value():
        raise PersistenceError("DATABASE_URL is not configured")

    pool = ConnectionPool(
        conninfo=settings.DATABASE_URL.get_secret_value(),
        min_size=1,
        max_size=settings.DB_POOL_MAX_SIZE,
        # Required by the LangGraph Postgres checkpointer
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=False,
    )

    try:
        pool.open(wait=True, timeout=settings.DB_CONNECT_TIMEOUT_SECONDS)

    except (PoolTimeout, psycopg.OperationalError) as error:
        pool.close()
        # The connection string may contain a password; never log it.
        raise PersistenceError(
            "Could not connect to PostgreSQL. Check DATABASE_URL and "
            "that the server is running."
        ) from error

    return pool


@contextmanager
def open_persistence(settings: Settings) -> Iterator[Persistence]:
    """
    Open the configured persistence backend.

    "postgres": LangGraph PostgresSaver on a connection pool; the
    checkpoint tables are created if missing.
    "memory": in-process saver for development and tests (state is
    lost when the process exits).
    """

    if settings.PERSISTENCE_BACKEND == "memory":
        logger.warning("Using in-memory persistence; executions will not survive restarts")
        yield Persistence(InMemorySaver())
        return

    import psycopg
    from langgraph.checkpoint.postgres import PostgresSaver

    pool = _open_pool(settings)

    try:
        checkpointer = PostgresSaver(pool)

        try:
            checkpointer.setup()
        except psycopg.Error as error:
            raise PersistenceError(f"Could not initialize checkpoint tables: {error}") from error

        logger.info("PostgreSQL persistence ready")
        yield Persistence(checkpointer, pool)

    finally:
        pool.close()
