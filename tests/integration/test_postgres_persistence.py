"""
PostgreSQL persistence tests.

Requires a reachable database; set TEST_DATABASE_URL, e.g.
postgresql://dfgen:dfgen_test@127.0.0.1:55432/dfgen_test
"""

import os
import uuid

import pytest

from app.core.config import Settings
from app.infrastructure.persistence import open_persistence
from app.infrastructure.project_repository import (
    PostgresProjectRepository,
    ProjectRecord,
)
from app.services.docker_validator import CommandResult
from app.workflows import PipelineDependencies, compile_pipeline, initial_state, run_config

from conftest import FakeDocker, FakeLLM, failed_build, repair


pytestmark = pytest.mark.integration

DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://dfgen:dfgen_test@127.0.0.1:55432/dfgen_test",
)


@pytest.fixture
def pg_settings():
    return Settings(
        _env_file=None,
        GROQ_API_KEY="gsk_test",
        PERSISTENCE_BACKEND="postgres",
        DATABASE_URL=DATABASE_URL,
        DOCKER_SMOKE_TEST_SECONDS=0,
    )


def pipeline(persistence, settings, llm=None, docker=None):
    return compile_pipeline(
        PipelineDependencies(settings, llm or FakeLLM(), docker or FakeDocker()),
        checkpointer=persistence.checkpointer,
    )


def test_state_survives_process_restart(pg_settings, fastapi_project):

    thread_id = uuid.uuid4().hex

    with open_persistence(pg_settings) as persistence:
        values = pipeline(persistence, pg_settings).invoke(
            initial_state("pg1", str(fastapi_project)), run_config(thread_id)
        )
        assert values["status"] == "completed"

    # New pool, new checkpointer, new graph: simulates a new process
    with open_persistence(pg_settings) as persistence:
        graph = pipeline(persistence, pg_settings)
        snapshot = graph.get_state(run_config(thread_id))

        assert snapshot.values["final_result"]["status"] == "success"
        assert snapshot.next == ()

        history = list(graph.get_state_history(run_config(thread_id)))
        assert {item.values.get("current_stage") for item in history} >= {
            "project_scanner", "llm_analyzer", "docker_build_validator", "final_output",
        }


def test_interrupted_execution_resumes_after_restart(pg_settings, fastapi_project):

    thread_id = uuid.uuid4().hex
    first_docker = FakeDocker([failed_build(), RuntimeError("host crashed")])
    llm = FakeLLM(repairs=[repair("Fixed dependency")])

    with open_persistence(pg_settings) as persistence:
        with pytest.raises(RuntimeError, match="host crashed"):
            pipeline(persistence, pg_settings, llm, first_docker).invoke(
                initial_state("pg2", str(fastapi_project)), run_config(thread_id)
            )

    with open_persistence(pg_settings) as persistence:
        resumed_docker = FakeDocker([CommandResult(0, "ok", 1.0)])
        graph = pipeline(persistence, pg_settings, FakeLLM(), resumed_docker)

        snapshot = graph.get_state(run_config(thread_id))
        assert snapshot.next == ("docker_build_validator",)
        # Attempt 1 history and the repaired Dockerfile were persisted
        assert len(snapshot.values["attempts"]) == 1
        assert snapshot.values["attempt_number"] == 2

        values = graph.invoke(None, run_config(thread_id))

    assert values["final_result"]["status"] == "success"
    assert [a["status"] for a in values["attempts"]] == ["failed", "success"]
    assert values["attempts"][1]["correction"]["changes"] == ["Fixed dependency"]
    assert len(resumed_docker.builds) == 1


def test_postgres_project_repository(pg_settings):

    project_id = uuid.uuid4().hex

    with open_persistence(pg_settings) as persistence:
        repository = PostgresProjectRepository(persistence.pool)
        repository.setup()

        repository.create(ProjectRecord(
            project_id=project_id, name="demo", source_path="/tmp/demo",
            upload_info={"files": 3},
        ))

        updated = repository.update(
            project_id, status="running", thread_ids=["t1"], current_thread_id="t1",
        )

        assert updated.status == "running"
        assert updated.upload_info == {"files": 3}

        fetched = repository.get(project_id)
        assert fetched.thread_ids == ["t1"]
        assert project_id in [r.project_id for r in repository.list_by_status("running")]
        assert repository.get("missing-" + project_id) is None

        with pytest.raises(ValueError):
            repository.update(project_id, **{"status; DROP TABLE x": "y"})


def test_postgres_list_recent(pg_settings):

    with open_persistence(pg_settings) as persistence:
        repository = PostgresProjectRepository(persistence.pool)
        repository.setup()

        ids = [uuid.uuid4().hex for _ in range(2)]
        for project_id in ids:
            repository.create(ProjectRecord(project_id=project_id, name="n", source_path="/x"))

        recent = [record.project_id for record in repository.list_recent(2)]

        assert recent == list(reversed(ids))
