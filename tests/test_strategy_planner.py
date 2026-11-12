
import pytest

from app.services.environment_analyzer import analyze_runtime
from app.services.strategy_planner import (
    StrategyPlanningError,
    plan_strategy,
    strategy_planner_node,
)


def plan(files: dict):
    return plan_strategy(analyze_runtime(files))


def test_python_strategy():

    strategy = plan({
        "requirements.txt": "fastapi\npsycopg2\n",
        "main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
        ".python-version": "3.11",
    })

    assert strategy.strategy_name == "python"
    assert strategy.runtime_image == "python:3.11-slim"
    assert strategy.multi_stage is False
    assert strategy.system_packages == ["libpq-dev", "gcc"]
    assert strategy.dependency_files == ["requirements.txt"]
    assert strategy.copy_source_before_install is False
    assert strategy.start_command == [
        "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000",
    ]
    assert strategy.expose_port == 8000
    assert strategy.user == "app" and strategy.create_user is True
    assert strategy.env["PYTHONUNBUFFERED"] == "1"
    assert "__pycache__" in strategy.dockerignore
    assert ".env" in strategy.dockerignore


def test_shell_form_used_for_variable_expansion():

    strategy = plan({
        "requirements.txt": "gunicorn\nflask\n",
        "Procfile": "web: gunicorn app:app --bind 0.0.0.0:$PORT\n",
    })

    assert strategy.use_shell is True
    assert strategy.start_command[:2] == ["sh", "-c"]


def test_node_server_without_build_installs_production_dependencies():

    strategy = plan({
        "package.json": (
            '{"scripts": {"start": "node index.js"},'
            ' "dependencies": {"express": "4"}}'
        ),
        "package-lock.json": "{}",
    })

    assert strategy.strategy_name == "node"
    assert strategy.runtime_image == "node:22-slim"
    assert strategy.install_command == "npm ci --omit=dev"
    assert strategy.user == "node" and strategy.create_user is False
    assert strategy.env["NODE_ENV"] == "production"
    assert "node_modules" in strategy.dockerignore


def test_node_with_build_is_multi_stage_and_pruned():

    strategy = plan({
        "package.json": (
            '{"scripts": {"build": "tsc", "start": "node dist/index.js"},'
            ' "dependencies": {"express": "4"}}'
        ),
        "pnpm-lock.yaml": "",
    })

    assert strategy.strategy_name == "node_build"
    assert strategy.multi_stage is True
    assert strategy.prepare_command == "corepack enable"
    assert strategy.install_command == "pnpm install --frozen-lockfile"
    assert strategy.prune_command == "pnpm prune --prod"


def test_static_site_uses_unprivileged_nginx():

    strategy = plan({
        "package.json": (
            '{"scripts": {"build": "vite build"},'
            ' "dependencies": {"react": "19"}}'
        ),
    })

    assert strategy.strategy_name == "node_static_nginx"
    assert strategy.runtime_image.startswith("nginxinc/nginx-unprivileged")
    assert strategy.builder_image == "node:22-slim"
    assert strategy.build_output == "dist"
    assert strategy.expose_port == 8080
    assert strategy.user == "nginx"


def test_spring_maven_strategy():

    strategy = plan({
        "pom.xml": (
            "<project><properties><java.version>17</java.version></properties>"
            "<dependencies><dependency><groupId>org.springframework.boot"
            "</groupId><artifactId>spring-boot-starter-web</artifactId>"
            "</dependency></dependencies></project>"
        ),
    })

    assert strategy.strategy_name == "java_maven"
    assert strategy.builder_image == "maven:3.9-eclipse-temurin-17"
    assert strategy.runtime_image == "eclipse-temurin:17-jre"
    assert strategy.multi_stage is True
    assert strategy.start_command == ["java", "-jar", "/app/app.jar"]
    assert strategy.expose_port == 8080
    assert "target" in strategy.dockerignore


def test_go_strategy_uses_distroless():

    strategy = plan({
        "go.mod": "module x\n\ngo 1.22\n",
        "main.go": "package main\n\nfunc main() {}\n",
    })

    assert strategy.builder_image == "golang:1.22"
    assert "distroless" in strategy.runtime_image
    assert strategy.user == "nonroot"


def test_monorepo_build_context():

    strategy = plan({
        "frontend/package.json": '{"scripts": {"build": "vite build"}}',
        "api/requirements.txt": "flask\ngunicorn\n",
        "api/app.py": "from flask import Flask\napp = Flask(__name__)\n",
    })

    assert strategy.build_context == "api"


def test_secrets_are_listed_not_baked():

    strategy = plan({
        "requirements.txt": "flask\ngunicorn\n",
        "app.py": (
            "import os\nfrom flask import Flask\napp = Flask(__name__)\n"
            "app.secret_key = os.environ['SECRET_KEY']\n"
        ),
    })

    assert "SECRET_KEY" in strategy.runtime_env_required
    assert "SECRET_KEY" not in strategy.env


def test_unknown_start_command_raises():

    with pytest.raises(StrategyPlanningError):
        plan({"requirements.txt": "requests\n"})


def test_unsupported_runtime_raises():

    with pytest.raises(StrategyPlanningError):
        plan({})


def test_node_reports_planning_error():

    result = strategy_planner_node({"runtime_config": analyze_runtime({}).model_dump()})

    assert result["errors"][0]["error_type"] == "StrategyPlanningError"
    assert "build_strategy" not in result
