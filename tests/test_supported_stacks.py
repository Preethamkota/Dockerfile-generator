
import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import Settings
from app.services.completeness_checker import (
    check_completeness,
    make_completeness_checker_node,
)
from app.services.environment_analyzer import (
    DEFAULT_STACKS,
    analyze_runtime,
    make_runtime_analyzer_node,
    stack_for,
)
from app.workflows import PipelineDependencies, compile_pipeline, initial_state, run_config

from conftest import FakeDocker, FakeLLM


RUNTIMES = {"python", "node", "java", "go"}
SCOPE = list(DEFAULT_STACKS)

EXPRESS = '{"scripts": {"start": "node index.js"}, "dependencies": {"express": "4"}}'
SPRING_POM = (
    "<project><dependencies><dependency><groupId>org.springframework.boot"
    "</groupId><artifactId>spring-boot-starter-web</artifactId>"
    "</dependency></dependencies></project>"
)

PROJECTS = {
    "fastapi": {"requirements.txt": "fastapi\n", "main.py": "from fastapi import FastAPI\napp = FastAPI()\n"},
    "django": {"requirements.txt": "django\ngunicorn\n", "manage.py": "", "site/wsgi.py": "application = get_wsgi_application()"},
    "express": {"package.json": EXPRESS},
    "spring": {"pom.xml": SPRING_POM},
    "react": {"package.json": '{"scripts": {"build": "vite build"}, "dependencies": {"react": "19"}}'},
    "nextjs": {"package.json": '{"scripts": {"build": "next build", "start": "next start"}, "dependencies": {"next": "15"}}'},
    "fastify": {"package.json": '{"scripts": {"start": "node a.js"}, "dependencies": {"fastify": "5"}}'},
    "plain_java": {"pom.xml": "<project/>"},
    "go": {"go.mod": "module x\n\ngo 1.22\n", "main.go": "package main\n\nfunc main() {}\n"},
}


def test_default_scope():

    assert DEFAULT_STACKS == ("python", "express", "spring_boot")
    assert Settings(_env_file=None).SUPPORTED_STACKS == SCOPE


@pytest.mark.parametrize(
    "runtime, framework, kind, expected",
    [
        ("python", "Django", "server", "python"),
        ("python", None, "unknown", "python"),
        ("node", "Express", "server", "express"),
        ("node", "Next.js", "server", "nextjs"),
        ("node", "React", "static_site", "static_site"),
        ("node", "Koa", "server", "node"),
        ("java", "Spring Boot", "server", "spring_boot"),
        ("java", None, "cli", "java"),
        ("go", None, "server", "go"),
        (None, None, None, None),
    ],
)
def test_stack_mapping(runtime, framework, kind, expected):

    assert stack_for(runtime, framework, kind) == expected


@pytest.mark.parametrize("name", ["fastapi", "django", "express", "spring"])
def test_in_scope_projects_are_accepted(name):

    report = check_completeness(
        analyze_runtime(PROJECTS[name], supported_stacks=SCOPE),
        RUNTIMES,
        supported_stacks=SCOPE,
    )

    assert report.is_sufficient is True, report.summary


@pytest.mark.parametrize(
    "name, label",
    [
        ("react", "Static frontend"),
        ("nextjs", "Next.js"),
        ("fastify", "Node.js (non-Express)"),
        ("plain_java", "Java (non-Spring Boot)"),
        ("go", "Go"),
    ],
)
def test_out_of_scope_projects_are_rejected(name, label):

    report = check_completeness(
        analyze_runtime(PROJECTS[name], supported_stacks=SCOPE),
        RUNTIMES,
        supported_stacks=SCOPE,
    )

    assert report.is_sufficient is False
    assert "stack" in report.critical_missing
    assert f"{label} projects are not supported" in report.summary
    assert "Python, Express, Spring Boot" in report.summary


def test_scope_can_be_widened():

    report = check_completeness(
        analyze_runtime(PROJECTS["go"]),
        RUNTIMES,
        supported_stacks=SCOPE + ["go"],
    )

    assert report.is_sufficient is True


def test_in_scope_component_preferred_in_monorepo():

    contents = {
        "web/package.json": PROJECTS["nextjs"]["package.json"],
        "web/server.js": "",
        "api/requirements.txt": "fastapi\n",
        "api/main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
    }

    config = analyze_runtime(contents, supported_stacks=SCOPE)

    assert config.app_root == "api"
    assert "web (node)" in config.other_components


def test_express_still_preferred_over_spring_within_scope():

    contents = {
        "pom.xml": SPRING_POM,
        "gateway/package.json": EXPRESS,
    }

    assert analyze_runtime(contents, supported_stacks=SCOPE).app_root == "gateway"


def test_nodes_use_injected_settings():

    settings = Settings(_env_file=None, SUPPORTED_STACKS=["python"])
    state = {"file_contents": PROJECTS["express"]}

    state.update(make_runtime_analyzer_node(settings)(state))
    result = make_completeness_checker_node(settings)(state)

    assert result["status"] == "failed"
    assert "Express projects are not supported" in result["errors"][0]["message"]


def test_pipeline_rejects_out_of_scope_project(tmp_path, test_settings):

    root = tmp_path / "go-app"
    root.mkdir()
    for path, content in PROJECTS["go"].items():
        (root / path).write_text(content)

    docker = FakeDocker()
    graph = compile_pipeline(
        PipelineDependencies(test_settings, FakeLLM(), docker),
        checkpointer=InMemorySaver(),
    )

    values = graph.invoke(initial_state("p", str(root)), run_config(uuid.uuid4().hex))

    result = values["final_result"]
    assert result["status"] == "failed"
    assert result["failed_stage"] == "completeness_checker"
    assert "Go projects are not supported" in result["reason"]
    assert docker.builds == []
