
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.docker_validator import CommandResult
from app.workflows import PipelineDependencies

from conftest import FakeDocker, FakeLLM, failed_build


PREFIX = "/api/v1/projects"

FASTAPI_FILES = {
    "svc/app/main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
    "svc/requirements.txt": "fastapi\nuvicorn\n",
}


def zip_bytes(entries: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, content in entries.items():
            bundle.writestr(name, content)
    return buffer.getvalue()


@pytest.fixture
def make_client(tmp_path):

    clients = []

    def factory(docker=None, llm=None, **overrides):
        settings = Settings(
            _env_file=None,
            GROQ_API_KEY="gsk_test",
            PERSISTENCE_BACKEND="memory",
            STORAGE_DIR=str(tmp_path / "storage"),
            DOCKER_SMOKE_TEST_SECONDS=0,
            **overrides,
        )
        app = create_app(
            settings,
            PipelineDependencies(settings, llm or FakeLLM(), docker or FakeDocker()),
        )
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield factory

    for client in clients:
        client.__exit__(None, None, None)


def upload(client, entries=FASTAPI_FILES, filename="svc.zip", **data):
    return client.post(
        f"{PREFIX}/upload",
        files={"file": (filename, zip_bytes(entries), "application/zip")},
        data=data,
    )


def wait(client, project_id):
    client.app.state.runner.wait(project_id, timeout=30)


def test_health(make_client):

    response = make_client().get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok", "persistence": "memory", "docker_available": True,
    }


def test_upload_analyze_and_get_result(make_client):

    client = make_client()

    uploaded = upload(client, name="Orders API!")
    assert uploaded.status_code == 201
    body = uploaded.json()
    assert body["name"] == "Orders-API"
    assert body["file_count"] == 2
    assert body["status"] == "uploaded"
    project_id = body["project_id"]

    started = client.post(f"{PREFIX}/{project_id}/analyze")
    assert started.status_code == 202
    assert started.json()["status"] == "running"

    wait(client, project_id)

    status = client.get(f"{PREFIX}/{project_id}/status").json()
    assert status["name"] == "Orders-API"
    assert status["status"] == "completed"
    assert status["current_stage"] == "final_output"
    assert status["attempts_used"] == 1
    assert status["max_attempts"] == 3

    result = client.get(f"{PREFIX}/{project_id}/result")
    assert result.status_code == 200
    result = result.json()
    assert result["status"] == "success"
    assert result["dockerfile"].startswith("FROM python")
    assert result["summary"]["framework"] == "FastAPI"
    assert "node_modules" not in result["dockerignore"]

    history = client.get(f"{PREFIX}/{project_id}/history").json()
    assert len(history["attempts"]) == 1
    assert history["attempts"][0]["status"] == "success"
    assert history["checkpoints"]
    assert history["thread_ids"] == [started.json()["thread_id"]]


def test_failed_build_history_and_result(make_client):

    client = make_client(
        docker=FakeDocker([failed_build()]),
        llm=FakeLLM(repairs=[
            {"diagnosis": "d", "changes": ["c1"], "dockerfile": "FROM python:3.12\nUSER app\nCMD [\"python\"]"},
            {"diagnosis": "d", "changes": ["c2"], "dockerfile": "FROM python:3.12\nUSER app\nCMD [\"python\"]"},
        ]),
    )

    project_id = upload(client).json()["project_id"]
    client.post(f"{PREFIX}/{project_id}/analyze")
    wait(client, project_id)

    result = client.get(f"{PREFIX}/{project_id}/result").json()
    assert result["status"] == "failed"
    assert result["attempts_used"] == 3
    assert "after 3 build attempts" in result["reason"]

    history = client.get(f"{PREFIX}/{project_id}/history").json()
    attempts = history["attempts"]
    assert [a["attempt_number"] for a in attempts] == [1, 2, 3]
    assert attempts[0]["error_analysis"]["category"] == "dependency_install"
    assert attempts[1]["correction"]["changes"] == ["c1"]

    assert client.get(f"{PREFIX}/{project_id}/status").json()["status"] == "failed"


def test_result_before_analysis_is_conflict(make_client):

    client = make_client()
    project_id = upload(client).json()["project_id"]

    response = client.get(f"{PREFIX}/{project_id}/result")

    assert response.status_code == 409
    assert "uploaded" in response.json()["detail"]


def test_resume_interrupted_execution(make_client):

    client = make_client(docker=FakeDocker([RuntimeError("crash"), CommandResult(0, "ok", 1)]))
    project_id = upload(client).json()["project_id"]

    client.post(f"{PREFIX}/{project_id}/analyze")
    wait(client, project_id)

    status = client.get(f"{PREFIX}/{project_id}/status").json()
    assert status["status"] == "interrupted"
    assert status["next_stages"] == ["docker_build_validator"]

    resumed = client.post(f"{PREFIX}/{project_id}/resume")
    assert resumed.status_code == 202
    wait(client, project_id)

    assert client.get(f"{PREFIX}/{project_id}/result").json()["status"] == "success"


def test_resume_without_execution_is_conflict(make_client):

    client = make_client()
    project_id = upload(client).json()["project_id"]

    assert client.post(f"{PREFIX}/{project_id}/resume").status_code == 409


def test_unknown_and_invalid_project_ids(make_client):

    client = make_client()

    assert client.get(f"{PREFIX}/{'0' * 32}/status").status_code == 404
    assert client.post(f"{PREFIX}/{'0' * 32}/analyze").status_code == 404
    assert client.get(f"{PREFIX}/not-a-valid-id/status").status_code == 422
    assert client.get(f"{PREFIX}/..%2F..%2Fetc/status").status_code in (404, 422)


def test_unsafe_archive_rejected(make_client):

    client = make_client()

    response = upload(client, {"../../evil.py": "x"})

    assert response.status_code == 400
    assert "traversal" in response.json()["detail"]


def test_non_archive_rejected(make_client):

    client = make_client()

    response = client.post(
        f"{PREFIX}/upload",
        files={"file": ("x.zip", b"plain text", "application/zip")},
    )

    assert response.status_code == 400


def test_upload_size_limit(make_client):

    client = make_client(MAX_UPLOAD_MB=1)

    response = client.post(
        f"{PREFIX}/upload",
        files={"file": ("big.zip", b"x" * (2 * 1024 * 1024), "application/zip")},
    )

    assert response.status_code == 413


def test_upload_requires_file(make_client):

    assert make_client().post(f"{PREFIX}/upload").status_code == 422


def test_projects_are_isolated_on_disk(make_client, tmp_path):

    client = make_client()

    first = upload(client).json()["project_id"]
    second = upload(client).json()["project_id"]

    projects = tmp_path / "storage" / "projects"

    assert first != second
    assert (projects / first / "source" / "svc" / "app" / "main.py").exists()
    assert (projects / second / "source" / "svc" / "app" / "main.py").exists()


def test_list_projects_newest_first(make_client):

    client = make_client()

    assert client.get(PREFIX).json() == {"projects": []}

    first = upload(client, name="first").json()["project_id"]
    second = upload(client, name="second").json()["project_id"]

    projects = client.get(PREFIX).json()["projects"]

    assert [p["project_id"] for p in projects] == [second, first]
    assert projects[0]["name"] == "second"
    assert projects[0]["status"] == "uploaded"
    assert projects[0]["file_count"] == 2

    assert len(client.get(f"{PREFIX}?limit=1").json()["projects"]) == 1
    assert client.get(f"{PREFIX}?limit=0").status_code == 422


def test_frontend_is_served_without_shadowing_api(tmp_path):

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")
    (dist / "assets" / "app.js").write_text("console.log('ui')")

    settings = Settings(_env_file=None, PERSISTENCE_BACKEND="memory", STORAGE_DIR=str(tmp_path / "s"))
    app = create_app(settings, PipelineDependencies(settings, FakeLLM(), FakeDocker()), frontend_dist=dist)

    with TestClient(app) as client:
        assert "id=root" in client.get("/").text
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/health").json()["status"] == "ok"
        assert client.get(f"{PREFIX}").status_code == 200
        assert client.get("/docs").status_code == 200


def test_api_only_without_frontend_build(tmp_path):

    settings = Settings(_env_file=None, PERSISTENCE_BACKEND="memory", STORAGE_DIR=str(tmp_path / "s"))
    app = create_app(settings, PipelineDependencies(settings, FakeLLM(), FakeDocker()), frontend_dist=tmp_path / "missing")

    with TestClient(app) as client:
        assert client.get("/").status_code == 404
        assert client.get("/health").status_code == 200
