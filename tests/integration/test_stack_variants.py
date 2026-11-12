
"""
Real Docker builds for each supported stack variant (Python, Express,
Spring Boot). Each project must build and start on the first attempt
from the deterministic template. Network access is required.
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

NO_LLM_ANALYSIS = {
    "project_summary": "test", "project_type": "api",
    "runtime": {"language": "unknown"}, "execution": {},
    "dependencies": {}, "build_requirements": {},
    "deployment_requirements": {},
}

EXPRESS_SERVER = (
    "const express = require('express');\n"
    "const app = express();\n"
    "app.get('/', (req, res) => res.send('ok'));\n"
    "app.listen(process.env.PORT || 3000);\n"
)

FLASK_APP = "from flask import Flask\n\napp = Flask(__name__)\n\n@app.get('/')\ndef home():\n    return 'ok'\n"

VARIANTS = {
    "django_gunicorn": ({
        "requirements.txt": "Django==5.1.4\ngunicorn==23.0.0\n",
        "manage.py": (
            "import os, sys\n\nif __name__ == '__main__':\n"
            "    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysite.settings')\n"
            "    from django.core.management import execute_from_command_line\n"
            "    execute_from_command_line(sys.argv)\n"
        ),
        "mysite/__init__.py": "",
        "mysite/settings.py": (
            "import os\nSECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'dev-only')\n"
            "DEBUG = False\nALLOWED_HOSTS = ['*']\nROOT_URLCONF = 'mysite.urls'\n"
            "INSTALLED_APPS = []\nMIDDLEWARE = []\n"
        ),
        "mysite/urls.py": "urlpatterns = []\n",
        "mysite/wsgi.py": (
            "import os\nfrom django.core.wsgi import get_wsgi_application\n"
            "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mysite.settings')\n"
            "application = get_wsgi_application()\n"
        ),
    }, "Django", "pip"),

    "flask_poetry": ({
        "pyproject.toml": (
            "[tool.poetry]\nname = 'poetry-app'\nversion = '0.1.0'\n"
            "description = ''\nauthors = []\npackage-mode = false\n\n"
            "[tool.poetry.dependencies]\npython = '^3.12'\n"
            "flask = '3.1.0'\ngunicorn = '23.0.0'\n"
        ),
        "app.py": FLASK_APP,
    }, "Flask", "poetry"),

    "fastapi_uv": ({
        "pyproject.toml": (
            "[project]\nname = 'uv-app'\nversion = '0.1.0'\n"
            "requires-python = '>=3.12'\n"
            "dependencies = ['fastapi==0.115.6', 'uvicorn==0.34.0']\n"
        ),
        "uv.lock": "version = 1\n",
        "main.py": "from fastapi import FastAPI\n\napp = FastAPI()\n",
    }, "FastAPI", "uv"),

    "flask_pipenv": ({
        "Pipfile": (
            "[[source]]\nurl = 'https://pypi.org/simple'\nverify_ssl = true\n"
            "name = 'pypi'\n\n[packages]\nflask = '==3.1.0'\n"
            "gunicorn = '==23.0.0'\n"
        ),
        "app.py": FLASK_APP,
    }, "Flask", "pipenv"),

    "express_typescript": ({
        "package.json": (
            '{"name": "ts-api", "version": "1.0.0",'
            ' "scripts": {"build": "tsc", "start": "node dist/index.js"},'
            ' "dependencies": {"express": "4.21.2"},'
            ' "devDependencies": {"typescript": "5.7.2", "@types/express": "5.0.0", "@types/node": "22.10.2"}}'
        ),
        "tsconfig.json": (
            '{"compilerOptions": {"target": "ES2022", "module": "commonjs",'
            ' "outDir": "dist", "strict": true, "esModuleInterop": true},'
            ' "include": ["src"]}'
        ),
        "src/index.ts": (
            "import express from 'express';\n"
            "const app = express();\n"
            "app.get('/', (_req, res) => { res.send('ok'); });\n"
            "app.listen(Number(process.env.PORT) || 3000);\n"
        ),
    }, "Express", "npm"),

    "express_pnpm": ({
        "package.json": (
            '{"name": "pnpm-api", "version": "1.0.0", "packageManager": "pnpm@9.15.0",'
            ' "scripts": {"start": "node server.js"},'
            ' "dependencies": {"express": "4.21.2"}}'
        ),
        "server.js": EXPRESS_SERVER,
    }, "Express", "pnpm"),

    "express_yarn": ({
        "package.json": (
            '{"name": "yarn-api", "version": "1.0.0", "packageManager": "yarn@1.22.22",'
            ' "scripts": {"start": "node server.js"},'
            ' "dependencies": {"express": "4.21.2"}}'
        ),
        "server.js": EXPRESS_SERVER,
    }, "Express", "yarn"),

    "spring_gradle": ({
        "settings.gradle": "rootProject.name = 'demo'\n",
        "build.gradle": (
            "plugins {\n"
            "    id 'java'\n"
            "    id 'org.springframework.boot' version '3.4.1'\n"
            "    id 'io.spring.dependency-management' version '1.1.7'\n"
            "}\n"
            "java { toolchain { languageVersion = JavaLanguageVersion.of(21) } }\n"
            "repositories { mavenCentral() }\n"
            "dependencies { implementation 'org.springframework.boot:spring-boot-starter-web' }\n"
        ),
        "src/main/java/com/example/demo/DemoApplication.java": (
            "package com.example.demo;\n\n"
            "import org.springframework.boot.SpringApplication;\n"
            "import org.springframework.boot.autoconfigure.SpringBootApplication;\n\n"
            "@SpringBootApplication\n"
            "public class DemoApplication {\n"
            "    public static void main(String[] args) {\n"
            "        SpringApplication.run(DemoApplication.class, args);\n"
            "    }\n"
            "}\n"
        ),
    }, "Spring Boot", "gradle"),
}


@pytest.fixture(scope="module")
def docker_settings():
    settings = Settings(
        _env_file=None,
        GROQ_API_KEY="gsk_test",
        PERSISTENCE_BACKEND="memory",
        DOCKER_BUILD_TIMEOUT_SECONDS=900,
        DOCKER_SMOKE_TEST_SECONDS=12,
        # First-attempt success is required; a failure ends with its
        # build log in the assertion message instead of a repair.
        MAX_BUILD_ATTEMPTS=1,
    )

    if not DockerExecutor(settings).is_available():
        pytest.skip("Docker daemon not available")

    return settings


@pytest.mark.parametrize("variant", list(VARIANTS))
def test_variant_builds_and_starts_first_time(variant, docker_settings, tmp_path):

    files, framework, package_manager = VARIANTS[variant]
    root = tmp_path / variant

    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    graph = compile_pipeline(
        PipelineDependencies(docker_settings, FakeLLM(analysis=NO_LLM_ANALYSIS)),
        checkpointer=InMemorySaver(),
    )

    values = graph.invoke(
        initial_state(uuid.uuid4().hex[:12], str(root)),
        run_config(uuid.uuid4().hex),
    )

    result = values["final_result"]
    attempts = values.get("attempts", [])

    assert result["status"] == "success", (
        result.get("reason"),
        values.get("dockerfile"),
        [
            (attempt.get("smoke_test"), attempt.get("logs_tail", "")[-3000:])
            for attempt in attempts
        ],
    )
    assert result["attempts_used"] == 1
    assert result["summary"]["framework"] == framework
    assert values["runtime_config"]["package_manager"]["value"] == package_manager
    assert result["smoke_test"]["status"] == "running", result["smoke_test"]
    assert result["image_validation"]["user"] not in ("", "root", "0")
