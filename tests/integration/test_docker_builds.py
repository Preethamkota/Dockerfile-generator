
"""
End-to-end pipeline runs with a real Docker daemon.

The LLM is faked so no API key is needed; Docker pulls base images
and installs dependencies from public registries (network required).
"""

import uuid
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import Settings
from app.services.docker_validator import DockerExecutor
from app.workflows import PipelineDependencies, compile_pipeline, initial_state, run_config

from conftest import FakeLLM


pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def docker_settings():
    settings = Settings(
        _env_file=None,
        GROQ_API_KEY="gsk_test",
        PERSISTENCE_BACKEND="memory",
        DOCKER_BUILD_TIMEOUT_SECONDS=600,
        DOCKER_SMOKE_TEST_SECONDS=4,
    )

    if not DockerExecutor(settings).is_available():
        pytest.skip("Docker daemon not available")

    return settings


def write(root: Path, files: dict[str, str]) -> Path:
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    return root


def run_pipeline(settings, project_root, llm=None):
    graph = compile_pipeline(
        PipelineDependencies(settings, llm or FakeLLM(analysis={
            "project_summary": "test", "project_type": "api",
            "runtime": {"language": "unknown"}, "execution": {},
            "dependencies": {}, "build_requirements": {},
            "deployment_requirements": {},
        })),
        checkpointer=InMemorySaver(),
    )
    return graph.invoke(
        initial_state(uuid.uuid4().hex[:12], str(project_root)),
        run_config(uuid.uuid4().hex),
    )


def assert_success(values):
    result = values["final_result"]
    assert result["status"] == "success", (
        result.get("reason"),
        [attempt.get("logs_tail", "")[-2000:] for attempt in values.get("attempts", [])],
    )
    return result


def test_fastapi_project_builds_and_starts(docker_settings, tmp_path):

    root = write(tmp_path / "fastapi-app", {
        "requirements.txt": "fastapi==0.115.6\nuvicorn==0.34.0\n",
        "app/__init__.py": "",
        "app/main.py": (
            "import os\nfrom fastapi import FastAPI\n\napp = FastAPI()\n\n"
            "@app.get('/')\ndef home():\n    return {'ok': True}\n"
        ),
        ".env": "SECRET_KEY=must-not-be-copied\n",
    })

    values = run_pipeline(docker_settings, root)
    result = assert_success(values)

    assert result["attempts_used"] == 1
    assert result["smoke_test"]["status"] == "running"
    assert result["image_validation"]["user"] == "app"
    assert "8000/tcp" in result["image_validation"]["exposed_ports"]


def test_express_project_builds_and_starts(docker_settings, tmp_path):

    root = write(tmp_path / "express-app", {
        "package.json": (
            '{"name": "express-app", "version": "1.0.0",'
            ' "scripts": {"start": "node server.js"},'
            ' "dependencies": {"express": "4.21.2"}}'
        ),
        "server.js": (
            "const express = require('express');\n"
            "const app = express();\n"
            "app.get('/', (req, res) => res.send('ok'));\n"
            "app.listen(process.env.PORT || 3000);\n"
        ),
    })

    result = assert_success(run_pipeline(docker_settings, root))

    assert result["summary"]["port"] == 3000
    assert result["smoke_test"]["status"] == "running"
    assert result["image_validation"]["user"] == "node"


def test_static_frontend_builds_with_nginx(docker_settings, tmp_path):

    # Static sites are outside the default scope; enable the stack.
    docker_settings = docker_settings.model_copy(
        update={"SUPPORTED_STACKS": docker_settings.SUPPORTED_STACKS + ["static_site"]}
    )

    root = write(tmp_path / "static-app", {
        "package.json": (
            '{"name": "static-app", "version": "1.0.0",'
            ' "scripts": {"build": "node build.js"},'
            ' "dependencies": {"react": "18.3.1"}}'
        ),
        "build.js": (
            "const fs = require('fs');\n"
            "fs.mkdirSync('dist', {recursive: true});\n"
            "fs.copyFileSync('index.html', 'dist/index.html');\n"
        ),
        "index.html": "<!doctype html><title>ok</title>",
    })

    result = assert_success(run_pipeline(docker_settings, root))

    assert result["summary"]["strategy"] == "node_static_nginx"
    assert result["smoke_test"]["status"] == "running"


def test_build_failure_is_repaired_with_real_docker(docker_settings, tmp_path):

    root = write(tmp_path / "broken-app", {
        "requirements.txt": "dfgen-package-that-does-not-exist==9.9.9\n",
        "main.py": (
            "import time\n\nif __name__ == '__main__':\n"
            "    while True:\n        time.sleep(1)\n"
        ),
    })

    repaired = (
        "FROM python:3.12-slim\n"
        "WORKDIR /app\n"
        "RUN useradd --system --uid 10001 app\n"
        "COPY main.py .\n"
        "USER app\n"
        'CMD ["python", "main.py"]\n'
    )

    llm = FakeLLM(
        analysis={
            "project_summary": "worker", "project_type": "worker",
            "runtime": {"language": "Python"}, "execution": {},
            "dependencies": {}, "build_requirements": {},
            "deployment_requirements": {},
        },
        repairs=[{
            "diagnosis": "Requirement does not exist on PyPI",
            "changes": ["Removed dependency installation"],
            "dockerfile": repaired,
        }],
    )

    values = run_pipeline(docker_settings, root, llm)
    result = assert_success(values)

    first, second = values["attempts"]
    assert first["status"] == "failed"
    assert first["error_analysis"]["category"] == "dependency_install"
    assert "dfgen-package-that-does-not-exist" in first["error_analysis"]["summary"]
    assert second["generated_by"] == "llm_repair"
    assert result["attempts_used"] == 2

    # The repair prompt carried the real Docker error
    prompt = llm.calls_for("GeneratedDockerfile")[0][1][1].content
    assert "dfgen-package-that-does-not-exist" in prompt
