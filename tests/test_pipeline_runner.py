
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.infrastructure.project_repository import (
    InMemoryProjectRepository,
    ProjectNotFoundError,
    ProjectRecord,
)
from app.services.docker_validator import CommandResult
from app.services.pipeline_runner import PipelineConflictError, PipelineRunner
from app.workflows import PipelineDependencies, compile_pipeline

from conftest import FakeDocker, FakeLLM


def make_runner(settings, project_root, docker=None):

    graph = compile_pipeline(
        PipelineDependencies(settings=settings, llm=FakeLLM(), docker=docker or FakeDocker()),
        checkpointer=InMemorySaver(),
    )
    repository = InMemoryProjectRepository()
    repository.create(ProjectRecord(
        project_id="p1", name="sample", source_path=str(project_root),
    ))

    return PipelineRunner(graph, repository, max_workers=1), repository


def test_start_runs_in_background_and_completes(test_settings, fastapi_project):

    runner, repository = make_runner(test_settings, fastapi_project)

    record = runner.start("p1")

    assert record.status == "running"
    assert record.current_thread_id in record.thread_ids

    runner.wait("p1", timeout=30)

    assert repository.get("p1").status == "completed"

    status = runner.status("p1")
    assert status["status"] == "completed"
    assert status["current_stage"] == "final_output"
    assert status["attempts_used"] == 1
    assert status["next_stages"] == []

    result = runner.result("p1")
    assert result["status"] == "success"
    assert result["dockerfile"].startswith("FROM python")

    history = runner.history("p1")
    assert len(history["attempts"]) == 1
    assert history["checkpoints"][0]["stage"] == "final_output"
    assert history["thread_ids"] == [record.current_thread_id]


def test_each_start_gets_new_thread(test_settings, fastapi_project):

    runner, _ = make_runner(test_settings, fastapi_project)

    first = runner.start("p1")
    runner.wait("p1", timeout=30)
    second = runner.start("p1")
    runner.wait("p1", timeout=30)

    assert first.current_thread_id != second.current_thread_id
    assert second.thread_ids == [first.current_thread_id, second.current_thread_id]


def test_failed_pipeline_records_reason(test_settings, tmp_path):

    empty = tmp_path / "empty"
    empty.mkdir()
    runner, repository = make_runner(test_settings, empty)

    runner.start("p1")
    runner.wait("p1", timeout=30)

    record = repository.get("p1")
    assert record.status == "failed"
    assert "Cannot generate" in record.error


def test_interrupted_execution_can_be_resumed(test_settings, fastapi_project):

    docker = FakeDocker([RuntimeError("worker died"), CommandResult(0, "ok", 1.0)])
    runner, repository = make_runner(test_settings, fastapi_project, docker)

    runner.start("p1")
    runner.wait("p1", timeout=30)

    record = repository.get("p1")
    assert record.status == "interrupted"
    assert "worker died" in record.error
    assert runner.status("p1")["next_stages"] == ["docker_build_validator"]

    resumed = runner.resume("p1")
    assert resumed.current_thread_id == record.current_thread_id

    runner.wait("p1", timeout=30)

    assert repository.get("p1").status == "completed"
    assert runner.result("p1")["status"] == "success"


def test_resume_finished_execution_is_rejected(test_settings, fastapi_project):

    runner, _ = make_runner(test_settings, fastapi_project)
    runner.start("p1")
    runner.wait("p1", timeout=30)

    with pytest.raises(PipelineConflictError, match="already finished"):
        runner.resume("p1")


def test_resume_without_execution_is_rejected(test_settings, fastapi_project):

    runner, _ = make_runner(test_settings, fastapi_project)

    with pytest.raises(PipelineConflictError, match="never been analyzed"):
        runner.resume("p1")


def test_double_start_is_rejected(test_settings, fastapi_project):

    runner, repository = make_runner(test_settings, fastapi_project)
    repository.update("p1", status="running")

    with pytest.raises(PipelineConflictError):
        runner.start("p1")


def test_recover_interrupted_after_restart(test_settings, fastapi_project):

    runner, repository = make_runner(test_settings, fastapi_project)
    repository.update("p1", status="running", current_thread_id="t-old")

    recovered = runner.recover_interrupted()

    assert recovered == ["p1"]
    assert repository.get("p1").status == "interrupted"


def test_unknown_project(test_settings, fastapi_project):

    runner, _ = make_runner(test_settings, fastapi_project)

    with pytest.raises(ProjectNotFoundError):
        runner.status("missing")
