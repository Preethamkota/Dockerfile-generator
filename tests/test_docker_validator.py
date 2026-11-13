
import json
import os
from pathlib import Path

import pytest

from app.core.config import Settings
from app.services.docker_validator import (
    BuildContextError,
    CommandResult,
    DockerExecutor,
    analyze_build_failure,
    decide,
    make_build_evaluator_node,
    make_docker_build_node,
    prepare_build_context,
    route_after_evaluation,
    validate_image,
)
from app.services.docker_validator.executor import docker_environment, run_command


DOCKERFILE = 'FROM python:3.12-slim\nCOPY . .\nUSER app\nCMD ["python", "main.py"]\n'

GOOD_IMAGE = {
    "Size": 123,
    "Config": {
        "User": "app",
        "Cmd": ["python", "main.py"],
        "ExposedPorts": {"8000/tcp": {}},
    },
}


class FakeRunner:
    """Records Docker commands and returns scripted results."""

    def __init__(self, build=None, image=GOOD_IMAGE, smoke_state="true 0",
                 smoke_logs="", run_code=0):
        self.calls = []
        self.build = build or CommandResult(0, "#1 DONE", 1.0)
        self.image = image
        self.smoke_state = smoke_state
        self.smoke_logs = smoke_logs
        self.run_code = run_code
        self.build_context_files = None

    def __call__(self, arguments, timeout):
        self.calls.append(arguments)
        command = arguments[1]

        if command == "build":
            context = Path(arguments[-1])
            self.build_context_files = sorted(
                path.relative_to(context).as_posix()
                for path in context.rglob("*") if path.is_file()
            )
            return self.build
        if command == "image" and arguments[2] == "inspect":
            if self.image is None:
                return CommandResult(1, "No such image", 0.1)
            return CommandResult(0, json.dumps(self.image), 0.1)
        if command == "run":
            return CommandResult(self.run_code, "container-id" if self.run_code == 0 else self.smoke_logs, 0.1)
        if command == "inspect":
            return CommandResult(0, self.smoke_state, 0.1)
        if command == "logs":
            return CommandResult(0, self.smoke_logs, 0.1)
        return CommandResult(0, "", 0.1)

    def commands(self, name):
        return [call for call in self.calls if call[1] == name]


def make_settings(**overrides):
    defaults = {"DOCKER_SMOKE_TEST_SECONDS": 0}
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "main.py").write_text("print('hi')")
    (root / "requirements.txt").write_text("flask\n")
    return root


def state_for(project, **overrides):
    state = {
        "project_id": "abc123",
        "project_root": str(project),
        "attempt_number": 1,
        "dockerfile": DOCKERFILE,
        "dockerignore": ".git\n",
        "build_strategy": {"build_context": ".", "expose_port": 8000},
        "runtime_config": {"application_kind": "server"},
        "current_generation": {"generated_by": "template"},
        "attempts": [],
    }
    state.update(overrides)
    return state


def build_node(runner, **settings):
    active = make_settings(**settings)
    return make_docker_build_node(
        DockerExecutor(active, runner=runner, sleep=lambda _: None), active
    )


# ------------------------------------------------------------------
# Build context
# ------------------------------------------------------------------

def test_context_excludes_secrets_symlinks_and_vendor_dirs(project, tmp_path):

    (project / ".env").write_text("SECRET=1")
    (project / "certs").mkdir()
    (project / "certs" / "server.key").write_text("key")
    (project / "node_modules").mkdir()
    (project / "node_modules" / "x.js").write_text("")
    (project / ".git").mkdir()
    (project / ".git" / "config").write_text("")
    (project / "venv-custom").mkdir()
    (project / "venv-custom" / "pyvenv.cfg").write_text("")
    outside = tmp_path / "outside.txt"
    outside.write_text("host secret")
    (project / "link.txt").symlink_to(outside)
    (project / "gradlew").write_text("#!/bin/sh")
    os.chmod(project / "gradlew", 0o4755)

    context = prepare_build_context(project, ".", DOCKERFILE, ".git\n", 10**8, 1000)

    try:
        files = sorted(
            path.relative_to(context).as_posix()
            for path in context.rglob("*") if path.is_file()
        )
        assert files == [
            ".dockerignore", "Dockerfile", "gradlew", "main.py", "requirements.txt",
        ]
        mode = (context / "gradlew").stat().st_mode
        assert mode & 0o111            # still executable
        assert not mode & 0o4000       # setuid dropped
        assert (context / "Dockerfile").read_text() == DOCKERFILE
    finally:
        import shutil
        shutil.rmtree(context)


def test_context_uses_subdirectory(project):

    (project / "api").mkdir()
    (project / "api" / "app.py").write_text("")

    context = prepare_build_context(project, "api", DOCKERFILE, "", 10**8, 1000)

    try:
        assert (context / "app.py").exists()
        assert not (context / "main.py").exists()
    finally:
        import shutil
        shutil.rmtree(context)


@pytest.mark.parametrize("build_context", ["..", "../..", "/etc", "missing"])
def test_context_outside_project_is_rejected(project, build_context):

    with pytest.raises(BuildContextError):
        prepare_build_context(project, build_context, DOCKERFILE, "", 10**8, 1000)


def test_context_limits(project):

    with pytest.raises(BuildContextError, match="files"):
        prepare_build_context(project, ".", DOCKERFILE, "", 10**8, 1)

    with pytest.raises(BuildContextError, match="MB"):
        prepare_build_context(project, ".", DOCKERFILE, "", 5, 1000)


# ------------------------------------------------------------------
# Executor
# ------------------------------------------------------------------

def test_docker_environment_excludes_secrets(monkeypatch):

    monkeypatch.setenv("GROQ_API_KEY", "gsk_secret")
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "x")

    env = docker_environment()

    assert "GROQ_API_KEY" not in env
    assert "DATABASE_URL" not in env
    assert "AWS_SECRET_ACCESS_KEY" not in env
    assert env["DOCKER_BUILDKIT"] == "1"


def test_run_command_timeout_and_missing_binary():

    timed_out = run_command(["sleep", "5"], timeout=1)

    assert timed_out.timed_out is True
    assert "timed out" in timed_out.output

    missing = run_command(["definitely-not-a-binary-dfgen"], timeout=5)

    assert missing.returncode == 127


def test_build_command_is_restricted(project):

    runner = FakeRunner()
    build_node(runner)(state_for(project))

    build = runner.commands("build")[0]
    joined = " ".join(build)

    assert "--progress=plain" in build
    for forbidden in ("--network", "--secret", "--ssh", "--build-arg", "--privileged", "host"):
        assert forbidden not in joined


def test_smoke_test_container_is_restricted(project):

    runner = FakeRunner()
    build_node(runner)(state_for(project))

    run = runner.commands("run")[0]

    assert run[run.index("--network") + 1] == "none"
    assert run[run.index("--cap-drop") + 1] == "ALL"
    assert "no-new-privileges" in run
    assert "--memory" in run and "--pids-limit" in run
    assert "--privileged" not in run
    assert not any("-v" == item or item.startswith("--volume") for item in run)
    # Smoke container is always removed
    assert runner.commands("rm")


# ------------------------------------------------------------------
# Build node
# ------------------------------------------------------------------

def test_successful_build(project):

    runner = FakeRunner()
    result = build_node(runner)(state_for(project))["build_result"]

    assert result["success"] is True
    assert result["image_tag"] == "dfgen-abc123:attempt-1"
    assert result["image_validation"]["valid"] is True
    assert result["smoke_test"]["status"] == "running"
    assert result["duration_seconds"] >= 0
    # Image removed after validation by default
    assert ["docker", "image", "rm", "--force", "dfgen-abc123:attempt-1"] in runner.calls
    # Build context contained the project and generated files only
    assert runner.build_context_files == [
        ".dockerignore", "Dockerfile", "main.py", "requirements.txt",
    ]


def test_keep_images_setting(project):

    runner = FakeRunner()
    build_node(runner, DOCKER_KEEP_IMAGES=True)(state_for(project))

    assert not any(call[1:3] == ["image", "rm"] for call in runner.calls)


def test_failed_build_is_analyzed(project):

    log = (
        "#8 [4/5] RUN pip install -r requirements.txt\n"
        "#8 1.2 ERROR: Could not find a version that satisfies the requirement flask==99\n"
        "#8 1.2 ERROR: No matching distribution found for flask==99\n"
        "#8 ERROR: process did not complete successfully: exit code: 1\n"
    )
    runner = FakeRunner(build=CommandResult(1, log, 3.0))

    result = build_node(runner)(state_for(project))["build_result"]

    assert result["success"] is False
    assert result["exit_code"] == 1
    analysis = result["error_analysis"]
    assert analysis["category"] == "dependency_install"
    assert "flask==99" in analysis["summary"]
    assert analysis["retryable"] is True
    # No image inspection or smoke test after a failed build
    assert not runner.commands("run")


def test_root_image_fails_validation(project):

    image = {"Config": {"User": "", "Cmd": ["x"]}}
    runner = FakeRunner(image=image)

    result = build_node(runner)(state_for(project))["build_result"]

    assert result["success"] is False
    assert result["error_analysis"]["category"] == "image_validation"


def test_fixable_startup_failure_triggers_repair(project):

    runner = FakeRunner(
        smoke_state="false 1",
        smoke_logs="ModuleNotFoundError: No module named 'flask'",
    )

    result = build_node(runner)(state_for(project))["build_result"]

    assert result["success"] is False
    assert result["error_analysis"]["category"] == "runtime_startup"


def test_environment_startup_failure_is_only_a_warning(project):

    runner = FakeRunner(
        smoke_state="false 1",
        smoke_logs="KeyError: 'DATABASE_URL'",
    )

    result = build_node(runner)(state_for(project))["build_result"]

    assert result["success"] is True
    assert any("environment variables" in item for item in result["warnings"])


def test_container_start_failure(project):

    runner = FakeRunner(run_code=127, smoke_logs='exec: "uvicorn": executable file not found in $PATH')

    result = build_node(runner)(state_for(project))["build_result"]

    assert result["error_analysis"]["category"] == "runtime_startup"


def test_smoke_test_can_be_disabled(project):

    runner = FakeRunner()

    result = build_node(runner, DOCKER_SMOKE_TEST=False)(state_for(project))["build_result"]

    assert result["success"] is True
    assert result["smoke_test"] is None
    assert not runner.commands("run")


def test_invalid_context_is_not_retryable(project):

    runner = FakeRunner()
    state = state_for(project, build_strategy={"build_context": "../escape"})

    result = build_node(runner)(state)["build_result"]

    assert result["error_analysis"]["category"] == "context_error"
    assert result["error_analysis"]["retryable"] is False
    assert not runner.commands("build")


def test_build_logs_are_redacted(project):

    log = "ERROR: failed\nGROQ_API_KEY=gsk_abcdefghijklmnopqrstuvwxyz123\n"
    runner = FakeRunner(build=CommandResult(1, log, 1.0))

    result = build_node(runner)(state_for(project))["build_result"]

    assert "gsk_abcdefghijklmnopqrstuvwxyz123" not in result["logs_tail"]
    assert "gsk_abcdefghijklmnopqrstuvwxyz123" not in result["error_analysis"]["excerpt"]


# ------------------------------------------------------------------
# Error analysis
# ------------------------------------------------------------------

@pytest.mark.parametrize(
    "log, category, retryable",
    [
        ("Cannot connect to the Docker daemon at unix:///var/run/docker.sock", "docker_unavailable", False),
        ("ERROR: pull access denied for pyhton, repository does not exist", "base_image", True),
        ('ERROR: failed to compute cache key: "/requirements.txt": not found', "missing_file", True),
        ("npm error code ERESOLVE\nnpm error ERESOLVE unable to resolve dependency tree", "dependency_install", True),
        ("Error: pg_config executable not found.", "dependency_install", True),
        ("[ERROR] COMPILATION ERROR :\n[ERROR] cannot find symbol", "compilation", True),
        ("src/index.ts(3,1): error TS2304: Cannot find name 'x'.", "compilation", True),
        ("/bin/sh: 1: uvicorn: not found\nexit code: 127", "command_not_found", True),
        ("Could not resolve host: pypi.org", "network", True),
        ("[command timed out after 900 seconds]", "timeout", False),
        ("write /var/lib: no space left on device", "disk_space", False),
        ("dockerfile parse error on line 3: unknown instruction: RUNN", "dockerfile_syntax", True),
        ("something odd happened", "unknown", True),
    ],
)
def test_build_failure_categories(log, category, retryable):

    analysis = analyze_build_failure(log)

    assert analysis.category == category
    assert analysis.retryable is retryable


def test_excerpt_strips_buildkit_prefix_and_is_bounded():

    log = "\n".join(f"#5 {i}.1 line {i}" for i in range(5000)) + "\n#5 ERROR: boom"

    analysis = analyze_build_failure(log)

    assert len(analysis.excerpt) <= 6100
    assert "ERROR: boom" in analysis.excerpt
    assert "#5 " not in analysis.excerpt


def test_validate_image_warnings():

    result = validate_image(GOOD_IMAGE, expected_port=9000)

    assert result["valid"] is True
    assert result["warnings"] == ["Port 9000 is not exposed"]
    assert validate_image(None, None)["valid"] is False


# ------------------------------------------------------------------
# Evaluator and retry policy
# ------------------------------------------------------------------

def test_decision_policy():

    success = {"success": True}
    retryable = {"success": False, "error_analysis": {"retryable": True}}
    fatal = {"success": False, "error_analysis": {"retryable": False}}

    assert decide(success, 1, 3) == "success"
    assert decide(retryable, 1, 3) == "retry"
    assert decide(retryable, 2, 3) == "retry"
    assert decide(retryable, 3, 3) == "give_up"
    assert decide(fatal, 1, 3) == "give_up"


def test_evaluator_records_attempt_history():

    node = make_build_evaluator_node(make_settings())

    state = {
        "dockerfile": DOCKERFILE,
        "dockerignore": ".git\n",
        "attempts": [],
        "current_generation": {
            "generated_by": "llm_repair",
            "correction": {"diagnosis": "d", "changes": ["c"]},
        },
        "build_result": {
            "attempt_number": 1,
            "success": False,
            "duration_seconds": 12.5,
            "exit_code": 1,
            "error_analysis": {"category": "compilation", "retryable": True},
            "logs_tail": "log",
        },
    }

    update = node(state)
    attempt = update["attempts"][0]

    assert update["build_decision"] == "retry"
    assert "status" not in update
    assert attempt["attempt_number"] == 1
    assert attempt["status"] == "failed"
    assert attempt["dockerfile"] == DOCKERFILE
    assert attempt["duration_seconds"] == 12.5
    assert attempt["error_analysis"]["category"] == "compilation"
    assert attempt["correction"]["changes"] == ["c"]


def test_evaluator_gives_up_after_three_attempts():

    node = make_build_evaluator_node(make_settings())

    update = node({
        "attempts": [{"attempt_number": 1}, {"attempt_number": 2}],
        "build_result": {
            "attempt_number": 3,
            "success": False,
            "error_analysis": {"retryable": True},
        },
    })

    assert update["build_decision"] == "give_up"
    assert update["status"] == "failed"


def test_routing():

    assert route_after_evaluation({"build_decision": "success"}) == "final_output"
    assert route_after_evaluation({"build_decision": "retry"}) == "dockerfile_generator"
    assert route_after_evaluation({"build_decision": "give_up"}) == "error_output"
    assert route_after_evaluation({}) == "error_output"


@pytest.mark.parametrize(
    "log, category, hint",
    [
        ("pyproject.toml changed significantly since poetry.lock was last generated. Run `poetry lock` to fix",
         "dependency_install", "poetry lock"),
        ("ERROR: Could not open requirements file: [Errno 2] No such file: '/app/requirements/prod.txt'",
         "missing_file", "copy the referenced requirements"),
        ("gyp ERR! stack Error: Could not find any Python installation to use",
         "dependency_install", "python3, make and g++"),
        ("BUG! exception in phase 'semantic analysis' Unsupported class file major version 61",
         "toolchain_mismatch", "Gradle wrapper"),
        ("Error: pg_config executable not found.", "dependency_install", "libpq-dev"),
    ],
)
def test_known_failures_get_repair_hints(log, category, hint):

    analysis = analyze_build_failure(log)

    assert analysis.category == category
    assert any(hint in item for item in analysis.hints)


def test_unrecognised_failure_has_no_hints():

    assert analyze_build_failure("something odd happened").hints == []
