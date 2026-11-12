
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import Settings
from app.infrastructure.persistence import PersistenceError, open_persistence
from app.infrastructure.project_repository import (
    InMemoryProjectRepository,
    ProjectNotFoundError,
    ProjectRecord,
)


def test_memory_backend():

    with open_persistence(Settings(_env_file=None, PERSISTENCE_BACKEND="memory")) as persistence:
        assert isinstance(persistence.checkpointer, InMemorySaver)
        assert persistence.backend == "memory"


def test_missing_database_url():

    settings = Settings(_env_file=None, PERSISTENCE_BACKEND="postgres")

    with pytest.raises(PersistenceError, match="DATABASE_URL"):
        with open_persistence(settings):
            pass


def test_unreachable_database_raises_without_leaking_password():

    settings = Settings(
        _env_file=None,
        PERSISTENCE_BACKEND="postgres",
        DATABASE_URL="postgresql://user:topsecret@127.0.0.1:1/db",
        DB_CONNECT_TIMEOUT_SECONDS=2,
    )

    with pytest.raises(PersistenceError) as error_info:
        with open_persistence(settings):
            pass

    assert "topsecret" not in str(error_info.value)


def test_in_memory_repository_round_trip():

    repository = InMemoryProjectRepository()
    repository.create(ProjectRecord(project_id="a", name="A", source_path="/x"))

    updated = repository.update("a", status="running", thread_ids=["t1"])

    assert updated.status == "running"
    assert repository.get("a").thread_ids == ["t1"]
    assert [r.project_id for r in repository.list_by_status("running")] == ["a"]
    assert repository.get("missing") is None

    with pytest.raises(ProjectNotFoundError):
        repository.update("missing", status="failed")


def test_repository_returns_copies():

    repository = InMemoryProjectRepository()
    repository.create(ProjectRecord(project_id="a", name="A", source_path="/x"))

    record = repository.get("a")
    record.thread_ids.append("mutated")

    assert repository.get("a").thread_ids == []
