
import os
from pathlib import Path

import pytest

from app.core.config import Settings
from app.services.docker_validator import CommandResult, SmokeTestResult


# ------------------------------------------------------------------
# Integration test selection
# ------------------------------------------------------------------

def pytest_addoption(parser):
    parser.addoption(
        "--integration",
        action="store_true",
        default=False,
        help="Run integration tests that need Docker and/or PostgreSQL",
    )


def pytest_collection_modifyitems(config, items):

    if config.getoption("--integration") or os.environ.get("RUN_INTEGRATION") == "1":
        return

    skip = pytest.mark.skip(reason="integration test: use --integration")

    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)


# ------------------------------------------------------------------
# Fakes
# ------------------------------------------------------------------

VALID_ANALYSIS = {
    "project_name": "sample",
    "project_summary": "Sample FastAPI service",
    "project_type": "api",
    "runtime": {"language": "Python", "runtime": "CPython"},
    "execution": {"entrypoint": "app/main.py", "port": 8000},
    "dependencies": {"production": ["fastapi", "uvicorn"]},
    "build_requirements": {"build_required": False},
    "deployment_requirements": {"expose_ports": [8000]},
}

REPAIRED_DOCKERFILE = (
    "FROM python:3.12-slim\n"
    "WORKDIR /app\n"
    "RUN useradd --system app\n"
    "COPY . .\n"
    "RUN pip install --no-cache-dir -r requirements.txt\n"
    "USER app\n"
    'CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0"]\n'
)

GOOD_IMAGE = {
    "Size": 1,
    "Config": {"User": "app", "Cmd": ["x"], "ExposedPorts": {"8000/tcp": {}}},
}


class FakeStructured:

    def __init__(self, llm, schema):
        self.llm = llm
        self.schema = schema

    def invoke(self, messages):
        self.llm.calls.append((self.schema.__name__, messages))

        if self.schema.__name__ == "ProjectAnalysis":
            if isinstance(self.llm.analysis, Exception):
                raise self.llm.analysis
            return self.llm.analysis

        if not self.llm.repairs:
            raise AssertionError("Unexpected repair request")

        return self.llm.repairs.pop(0)


class FakeLLM:
    """Chat model stub returning scripted structured outputs."""

    def __init__(self, analysis=None, repairs=None):
        self.analysis = analysis if analysis is not None else dict(VALID_ANALYSIS)
        self.repairs = list(repairs or [])
        self.calls = []

    def with_structured_output(self, schema, **kwargs):
        return FakeStructured(self, schema)

    def calls_for(self, schema_name):
        return [call for call in self.calls if call[0] == schema_name]


def repair(changes="Fixed"):
    return {
        "diagnosis": "Previous build failed",
        "changes": [changes],
        "dockerfile": REPAIRED_DOCKERFILE,
    }


class FakeDocker:
    """DockerExecutor stub. Outcomes are consumed per build call."""

    def __init__(self, outcomes=None, image=GOOD_IMAGE, smoke=None):
        self.outcomes = list(outcomes or [CommandResult(0, "built", 1.0)])
        self.image = image
        self.smoke = smoke or SmokeTestResult("running", None, "")
        self.builds = []

    def build(self, context_dir, tag):
        dockerfile = (Path(context_dir) / "Dockerfile").read_text()
        self.builds.append({"tag": tag, "dockerfile": dockerfile})

        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]

        if isinstance(outcome, Exception):
            raise outcome

        return outcome

    def inspect_image(self, tag):
        return self.image

    def smoke_test(self, tag):
        return self.smoke

    def remove_image(self, tag):
        pass

    def is_available(self):
        return True


def failed_build(message="ERROR: No matching distribution found for fastapi==0.0.0"):
    return CommandResult(1, f"#8 {message}\n#8 ERROR: exit code: 1", 2.0)


@pytest.fixture
def test_settings():
    return Settings(
        _env_file=None,
        GROQ_API_KEY="gsk_test",
        PERSISTENCE_BACKEND="memory",
        DOCKER_SMOKE_TEST_SECONDS=0,
        LLM_RATE_LIMIT_RETRIES=0,
    )


@pytest.fixture
def fastapi_project(tmp_path) -> Path:
    root = tmp_path / "sample"
    (root / "app").mkdir(parents=True)
    (root / "app" / "main.py").write_text(
        "from fastapi import FastAPI\n\napp = FastAPI()\n\n"
        "@app.get('/')\ndef home():\n    return {'ok': True}\n"
    )
    (root / "requirements.txt").write_text("fastapi\nuvicorn\n")
    return root
