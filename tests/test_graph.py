
import uuid

import groq
import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.workflows import (
    PipelineDependencies,
    compile_pipeline,
    initial_state,
    run_config,
)

from conftest import FakeDocker, FakeLLM, failed_build, repair
from app.services.docker_validator import CommandResult


def make_pipeline(settings, llm=None, docker=None, checkpointer=None):
    return compile_pipeline(
        PipelineDependencies(
            settings=settings,
            llm=llm or FakeLLM(),
            docker=docker or FakeDocker(),
        ),
        checkpointer=checkpointer or InMemorySaver(),
    )


def run(pipeline, project_root, thread_id=None):
    thread_id = thread_id or uuid.uuid4().hex
    values = pipeline.invoke(
        initial_state("proj1", str(project_root), "sample"),
        run_config(thread_id),
    )
    return values, thread_id


def test_successful_pipeline(test_settings, fastapi_project):

    llm = FakeLLM()
    docker = FakeDocker()

    values, _ = run(make_pipeline(test_settings, llm, docker), fastapi_project)

    assert values["status"] == "completed"
    result = values["final_result"]
    assert result["status"] == "success"
    assert result["attempts_used"] == 1
    assert result["summary"]["framework"] == "FastAPI"
    assert result["summary"]["start_command"].startswith("uvicorn app.main:app")
    assert "uvicorn" in result["dockerfile"]
    assert "docker run" in result["run_instructions"]

    # Every stage ran, LLM analysis included, no repair requested
    assert values["project_understanding"]["project_type"] == "api"
    assert len(llm.calls_for("ProjectAnalysis")) == 1
    assert llm.calls_for("GeneratedDockerfile") == []
    assert len(docker.builds) == 1
    assert values["attempts"][0]["generated_by"] == "template"


def test_failed_build_is_repaired(test_settings, fastapi_project):

    llm = FakeLLM(repairs=[repair("Unpinned fastapi")])
    docker = FakeDocker([failed_build(), CommandResult(0, "ok", 1.0)])

    values, _ = run(make_pipeline(test_settings, llm, docker), fastapi_project)

    assert values["final_result"]["status"] == "success"
    assert values["final_result"]["attempts_used"] == 2

    first, second = values["attempts"]
    assert first["status"] == "failed"
    assert first["error_analysis"]["category"] == "dependency_install"
    assert second["status"] == "success"
    assert second["generated_by"] == "llm_repair"
    assert second["correction"]["changes"] == ["Unpinned fastapi"]

    # The second build used the repaired Dockerfile
    assert docker.builds[1]["dockerfile"].strip() == second["dockerfile"].strip()

    # The repair prompt contained the build error
    prompt = llm.calls_for("GeneratedDockerfile")[0][1][1].content
    assert "No matching distribution" in prompt


def test_retries_stop_after_three_attempts(test_settings, fastapi_project):

    llm = FakeLLM(repairs=[repair("first"), repair("second")])
    docker = FakeDocker([failed_build()])

    values, _ = run(make_pipeline(test_settings, llm, docker), fastapi_project)

    assert values["status"] == "failed"
    assert len(docker.builds) == 3
    assert len(values["attempts"]) == 3
    assert [a["attempt_number"] for a in values["attempts"]] == [1, 2, 3]
    assert len(llm.calls_for("GeneratedDockerfile")) == 2

    result = values["final_result"]
    assert result["failed_stage"] == "docker_build_validator"
    assert "after 3 build attempts" in result["reason"]
    assert result["last_error"]["category"] == "dependency_install"


def test_non_retryable_failure_stops_immediately(test_settings, fastapi_project):

    llm = FakeLLM()
    docker = FakeDocker([
        CommandResult(1, "Cannot connect to the Docker daemon at unix:///var/run/docker.sock", 0.1)
    ])

    values, _ = run(make_pipeline(test_settings, llm, docker), fastapi_project)

    assert values["status"] == "failed"
    assert len(docker.builds) == 1
    assert llm.calls_for("GeneratedDockerfile") == []
    assert "non-recoverable" in values["final_result"]["reason"]


def test_unexpected_node_errors_propagate(test_settings, fastapi_project):

    # The fake raises AssertionError on an unscripted repair request;
    # programming errors are not swallowed by nodes.
    llm = FakeLLM(repairs=[])
    docker = FakeDocker([failed_build()])

    pipeline = make_pipeline(test_settings, llm, docker)

    with pytest.raises(AssertionError, match="Unexpected repair"):
        run(pipeline, fastapi_project)


def test_llm_repair_error_routes_to_error_output(test_settings, fastapi_project):

    request = httpx.Request("POST", "https://api.groq.com")

    class RateLimitedRepairLLM(FakeLLM):
        def with_structured_output(self, schema, **kwargs):
            structured = super().with_structured_output(schema, **kwargs)
            if schema.__name__ == "GeneratedDockerfile":
                def invoke(_):
                    raise groq.RateLimitError(
                        "limited", response=httpx.Response(429, request=request), body=None
                    )
                structured.invoke = invoke
            return structured

    values, _ = run(
        make_pipeline(test_settings, RateLimitedRepairLLM(), FakeDocker([failed_build()])),
        fastapi_project,
    )

    result = values["final_result"]
    assert result["status"] == "failed"
    assert result["failed_stage"] == "dockerfile_generator"
    assert "LLM provider rate limit" in result["reason"]


def test_llm_analysis_failure_degrades_gracefully(test_settings, fastapi_project):

    request = httpx.Request("POST", "https://api.groq.com")
    llm = FakeLLM(analysis=groq.APIConnectionError(request=request))

    values, _ = run(make_pipeline(test_settings, llm), fastapi_project)

    assert values["final_result"]["status"] == "success"
    assert values["project_understanding"] is None
    assert values["errors"][0]["stage"] == "llm_analyzer"
    assert any("LLM analysis unavailable" in w for w in values["final_result"]["warnings"])


def test_empty_project_fails_completeness(test_settings, tmp_path):

    empty = tmp_path / "empty"
    empty.mkdir()
    docker = FakeDocker()

    values, _ = run(make_pipeline(test_settings, docker=docker), empty)

    assert values["status"] == "failed"
    assert values["final_result"]["failed_stage"] == "completeness_checker"
    assert docker.builds == []


def test_missing_project_directory(test_settings, tmp_path):

    values, _ = run(make_pipeline(test_settings), tmp_path / "missing")

    assert values["final_result"]["failed_stage"] == "project_scanner"
    assert "file_contents" not in values


def test_interrupted_execution_resumes_from_checkpoint(test_settings, fastapi_project):

    llm = FakeLLM()
    docker = FakeDocker([RuntimeError("worker crashed"), CommandResult(0, "ok", 1.0)])
    pipeline = make_pipeline(test_settings, llm, docker)
    thread_id = uuid.uuid4().hex

    with pytest.raises(RuntimeError, match="worker crashed"):
        run(pipeline, fastapi_project, thread_id)

    snapshot = pipeline.get_state(run_config(thread_id))

    assert snapshot.next == ("docker_build_validator",)
    assert snapshot.values["dockerfile"].startswith("FROM python")

    # Resume: continues at the failed node, earlier stages are not re-run
    values = pipeline.invoke(None, run_config(thread_id))

    assert values["final_result"]["status"] == "success"
    assert len(llm.calls_for("ProjectAnalysis")) == 1
    assert len(values["attempts"]) == 1
    assert len(docker.builds) == 2


def test_checkpoint_history_is_inspectable(test_settings, fastapi_project):

    pipeline = make_pipeline(test_settings)
    _, thread_id = run(pipeline, fastapi_project)

    history = list(pipeline.get_state_history(run_config(thread_id)))
    stages = [item.values.get("current_stage") for item in history]

    assert "static_analyzer" in stages
    assert "final_output" in stages
    assert history[0].next == ()


def test_threads_are_isolated(test_settings, fastapi_project, tmp_path):

    pipeline = make_pipeline(test_settings)

    empty = tmp_path / "empty"
    empty.mkdir()

    first, thread_a = run(pipeline, fastapi_project)
    second, thread_b = run(pipeline, empty)

    assert first["status"] == "completed"
    assert second["status"] == "failed"
    assert pipeline.get_state(run_config(thread_a)).values["status"] == "completed"
