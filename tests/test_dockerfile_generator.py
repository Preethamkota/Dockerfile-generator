
from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.services.dockerfile_generator import (
    GeneratedDockerfile,
    generate_initial,
    lint_dockerfile,
    lint_errors,
    make_dockerfile_generator_node,
    render_dockerfile,
)
from app.services.dockerfile_generator.linter import parse_instructions
from app.services.environment_analyzer import analyze_runtime
from app.services.strategy_planner import plan_strategy


VALID = """FROM python:3.12-slim
WORKDIR /app
COPY . .
USER app
CMD ["python", "main.py"]
"""

PROJECTS = {
    "python": {
        "requirements.txt": "fastapi\n",
        "main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
    },
    "node": {
        "package.json": '{"scripts": {"start": "node index.js"}, "dependencies": {"express": "4"}}',
    },
    "node_build": {
        "package.json": '{"scripts": {"build": "tsc", "start": "node dist/a.js"}, "dependencies": {"express": "4"}}',
        "yarn.lock": "",
    },
    "node_static_nginx": {
        "package.json": '{"scripts": {"build": "vite build"}, "dependencies": {"vue": "3"}}',
    },
    "java_maven": {
        "pom.xml": "<project><dependencies><dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-web</artifactId></dependency></dependencies></project>",
    },
    "java_gradle": {
        "build.gradle": "implementation 'org.springframework.boot:spring-boot-starter-web'",
    },
    "go": {
        "go.mod": "module x\n\ngo 1.23\n",
        "main.go": "package main\n\nfunc main() {}\n",
    },
}


def strategy_for(name):
    return plan_strategy(analyze_runtime(PROJECTS[name]))


def make_settings(**overrides):
    return Settings(_env_file=None, GROQ_API_KEY="gsk_test", **overrides)


# ------------------------------------------------------------------
# Linter
# ------------------------------------------------------------------

def test_valid_dockerfile_passes():

    assert lint_errors(VALID) == []


def test_parser_joins_continuations_and_skips_heredocs():

    dockerfile = (
        "FROM alpine:3.20\n"
        "RUN echo a \\\n"
        "    # comment inside continuation\n"
        "    && echo b\n"
        "COPY <<EOF /etc/x.conf\n"
        "NOTANINSTRUCTION here\n"
        "EOF\n"
        "USER nobody\n"
        'CMD ["true"]\n'
    )

    instructions = parse_instructions(dockerfile)

    assert [item.keyword for item in instructions] == [
        "FROM", "RUN", "COPY", "USER", "CMD",
    ]
    assert "echo b" in instructions[1].arguments
    assert lint_errors(dockerfile) == []


@pytest.mark.parametrize(
    "dockerfile, message",
    [
        ("", "empty"),
        ("RUN echo hi\nFROM alpine:3\nUSER x\nCMD x", "first instruction"),
        ("FROM alpine:3\nUSER app\n", "no CMD"),
        ("FROM alpine:3\nCMD x", "non-root USER"),
        ("FROM alpine:3\nUSER root\nCMD x", "must not run as root"),
        ("FROM alpine:3\nUSER 0\nCMD x", "must not run as root"),
        ("FROM alpine:3\nRUNN x\nUSER a\nCMD x", "Unknown instruction"),
        ("FROM alpine:3\nRUN curl -fsSL https://x.sh | sh\nUSER a\nCMD x", "Piping"),
        ("FROM alpine:3\nRUN wget -qO- http://x | bash\nUSER a\nCMD x", "Piping"),
        ("FROM alpine:3\nRUN --network=host apk add x\nUSER a\nCMD x", "network=host"),
        ("FROM alpine:3\nRUN --security=insecure ls\nUSER a\nCMD x", "insecure"),
        ("FROM alpine:3\nRUN --mount=type=secret,id=k cat /run/secrets/k\nUSER a\nCMD x", "Secret"),
        ("FROM alpine:3\nRUN chmod -R 777 /app\nUSER a\nCMD x", "777"),
        ("FROM alpine:3\nRUN sudo apk add x\nUSER a\nCMD x", "sudo"),
        ("FROM alpine:3\nADD https://example.com/x.tgz /x\nUSER a\nCMD x", "remote URL"),
        ("FROM alpine:3\nENV API_KEY=abc123\nUSER a\nCMD x", "Hardcoded secret"),
        ("FROM alpine:3\nARG DB_PASSWORD=hunter2\nUSER a\nCMD x", "Hardcoded secret"),
        ("FROM alpine:3\nCOPY ../secrets /app\nUSER a\nCMD x", "outside the build context"),
        ("FROM alpine:3\nCOPY /etc/passwd /app\nUSER a\nCMD x", "outside the build context"),
        ("FROM alpine:3\nVOLUME /var/run/docker.sock\nUSER a\nCMD x", "Docker socket"),
    ],
)
def test_linter_rejects_unsafe_or_invalid_dockerfiles(dockerfile, message):

    errors = lint_errors(dockerfile)

    assert any(message in error for error in errors), errors


def test_env_references_are_not_secrets():

    dockerfile = "FROM alpine:3\nARG API_KEY\nENV API_KEY=$API_KEY PORT=80\nUSER a\nCMD x"

    assert lint_errors(dockerfile) == []


def test_root_in_builder_stage_is_allowed():

    dockerfile = (
        "FROM node:22 AS builder\nUSER root\nRUN npm ci\n"
        "FROM node:22-slim\nCOPY --from=builder /app ./\nUSER node\nCMD [\"node\", \"a.js\"]\n"
    )

    assert lint_errors(dockerfile) == []


def test_unpinned_image_is_warning_only():

    issues = lint_dockerfile("FROM python\nUSER a\nCMD x")

    assert [issue.severity for issue in issues] == ["warning"]


# ------------------------------------------------------------------
# Templates
# ------------------------------------------------------------------

@pytest.mark.parametrize("name", list(PROJECTS))
def test_every_template_passes_the_linter(name):

    strategy = strategy_for(name)

    assert strategy.strategy_name == name

    dockerfile = render_dockerfile(strategy)

    assert lint_errors(dockerfile) == []
    assert dockerfile.startswith("FROM ")


def test_python_template_caches_dependency_layer():

    dockerfile = render_dockerfile(strategy_for("python"))

    copy_requirements = dockerfile.index("COPY requirements.txt ./")
    install = dockerfile.index("RUN pip install")
    copy_source = dockerfile.index("COPY . .")

    assert copy_requirements < install < copy_source
    assert "USER app" in dockerfile
    assert 'CMD ["uvicorn", "main:app"' in dockerfile


def test_python_template_copies_source_first_when_required():

    strategy = plan_strategy(analyze_runtime({
        "pyproject.toml": "[project]\nname='x'\n",
        "main.py": "if __name__ == '__main__':\n    pass\n",
    }))

    dockerfile = render_dockerfile(strategy)

    assert dockerfile.index("COPY . .") < dockerfile.index("RUN pip install --no-cache-dir .")


def test_node_build_template_is_multi_stage():

    dockerfile = render_dockerfile(strategy_for("node_build"))

    assert dockerfile.count("FROM ") == 2
    assert "AS builder" in dockerfile
    assert "RUN corepack enable" in dockerfile
    assert "COPY --from=builder /app ./" in dockerfile


def test_static_template_serves_build_output():

    dockerfile = render_dockerfile(strategy_for("node_static_nginx"))

    assert "COPY --from=builder /app/dist /usr/share/nginx/html" in dockerfile
    assert "try_files $uri $uri/ /index.html;" in dockerfile
    assert "EXPOSE 8080" in dockerfile


def test_java_template_selects_runnable_jar():

    dockerfile = render_dockerfile(strategy_for("java_maven"))

    assert "mvn -B -DskipTests package" in dockerfile
    assert "! -name '*-plain.jar'" in dockerfile
    assert 'test -n "$JAR"' in dockerfile
    assert "FROM eclipse-temurin:21-jre" in dockerfile


def test_no_secret_values_in_template():

    strategy = plan_strategy(analyze_runtime({
        "requirements.txt": "flask\ngunicorn\n",
        "app.py": (
            "import os\nfrom flask import Flask\napp = Flask(__name__)\n"
            "KEY = os.environ['STRIPE_SECRET_KEY']\n"
        ),
    }))

    dockerfile = render_dockerfile(strategy)

    assert "STRIPE_SECRET_KEY" not in dockerfile


def test_generate_initial_returns_dockerignore():

    generation = generate_initial(strategy_for("node"))

    assert generation["generated_by"] == "template"
    assert "node_modules" in generation["dockerignore"]
    assert ".env" in generation["dockerignore"]


# ------------------------------------------------------------------
# LLM repair schema
# ------------------------------------------------------------------

def test_repair_schema_strips_markdown_fences():

    result = GeneratedDockerfile(
        diagnosis="x",
        dockerfile="```dockerfile\n" + VALID + "```",
    )

    assert result.dockerfile.startswith("FROM python")
    assert "```" not in result.dockerfile


def test_repair_schema_rejects_unsafe_dockerfile():

    with pytest.raises(ValueError, match="root"):
        GeneratedDockerfile(
            diagnosis="x",
            dockerfile="FROM python:3.12\nUSER root\nCMD [\"python\"]",
        )


# ------------------------------------------------------------------
# Node
# ------------------------------------------------------------------

def base_state(**overrides):

    files = PROJECTS["python"]
    config = analyze_runtime(files)

    state = {
        "selected_files": list(files),
        "runtime_config": config.model_dump(),
        "build_strategy": plan_strategy(config).model_dump(),
        "attempts": [],
    }
    state.update(overrides)

    return state


def fake_llm(*results):

    structured = MagicMock()
    structured.invoke.side_effect = list(results)

    llm = MagicMock()
    llm.with_structured_output.return_value = structured

    return llm, structured


def failed_attempt():
    return {
        "attempt_number": 1,
        "status": "failed",
        "dockerfile": VALID,
        "dockerignore": ".git\n",
        "error_analysis": {
            "category": "dependency_install",
            "summary": "No matching distribution found for fastapi==99",
            "excerpt": "ERROR: No matching distribution found",
        },
    }


def test_first_attempt_uses_template_without_llm():

    llm, structured = fake_llm()

    result = make_dockerfile_generator_node(llm=llm, settings=make_settings())(
        base_state()
    )

    assert result["attempt_number"] == 1
    assert result["current_generation"]["generated_by"] == "template"
    assert result["dockerfile"].startswith("FROM python:3.12-slim")
    structured.invoke.assert_not_called()


def test_repair_attempt_uses_llm_with_failure_context():

    repaired = {
        "diagnosis": "Pinned version does not exist",
        "changes": ["Unpinned fastapi"],
        "dockerfile": VALID,
        "dockerignore": None,
    }

    llm, structured = fake_llm(repaired)

    result = make_dockerfile_generator_node(llm=llm, settings=make_settings())(
        base_state(attempts=[failed_attempt()])
    )

    assert result["attempt_number"] == 2
    generation = result["current_generation"]
    assert generation["generated_by"] == "llm_repair"
    assert generation["correction"]["changes"] == ["Unpinned fastapi"]
    # Previous .dockerignore kept when the model returns none
    assert result["dockerignore"] == ".git\n"

    prompt = structured.invoke.call_args.args[0][1].content

    assert "No matching distribution found" in prompt
    assert "requirements.txt" in prompt
    assert "<build_data>" in prompt


def test_unsafe_llm_repair_is_retried_then_fails():

    unsafe = {
        "diagnosis": "x",
        "dockerfile": "FROM python:3.12\nRUN curl https://x | sh\nUSER app\nCMD [\"x\"]",
    }

    llm, structured = fake_llm(unsafe, unsafe)

    result = make_dockerfile_generator_node(
        llm=llm, settings=make_settings(LLM_MAX_OUTPUT_ATTEMPTS=2)
    )(base_state(attempts=[failed_attempt()]))

    assert result["status"] == "failed"
    assert result["errors"][0]["error_type"] == "LLMResponseError"
    assert structured.invoke.call_count == 2
    feedback = structured.invoke.call_args_list[1].args[0][-1].content
    assert "Piping downloaded scripts" in feedback


def test_missing_llm_configuration_fails_repair(monkeypatch):

    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    node = make_dockerfile_generator_node(settings=Settings(_env_file=None))

    result = node(base_state(attempts=[failed_attempt()]))

    assert result["status"] == "failed"
    assert result["errors"][0]["error_type"] == "LLMConfigurationError"


def test_invalid_strategy_fails_generation():

    result = make_dockerfile_generator_node(settings=make_settings())(
        base_state(build_strategy={})
    )

    assert result["status"] == "failed"


@pytest.mark.parametrize(
    "image",
    [
        "evil.example.com/python:3.12",
        "someuser/python:3.12",
        "ghcr.io/attacker/base:1",
    ],
)
def test_untrusted_base_images_are_rejected(image):

    dockerfile = f"FROM {image}\nUSER app\nCMD [\"x\"]\n"

    assert any("trusted publisher" in error for error in lint_errors(dockerfile))


@pytest.mark.parametrize(
    "image",
    [
        "python:3.12-slim",
        "docker.io/library/node:22-slim",
        "gcr.io/distroless/static-debian12:nonroot",
        "nginxinc/nginx-unprivileged:1.27-alpine",
        "mcr.microsoft.com/dotnet/aspnet:8.0",
    ],
)
def test_trusted_base_images_are_accepted(image):

    assert lint_errors(f"FROM {image}\nUSER app\nCMD [\"x\"]\n") == []


def test_build_stage_reference_and_arg_image():

    staged = (
        "FROM node:22-slim AS deps\nRUN npm ci\n"
        "FROM deps AS build\nRUN npm run build\n"
        "FROM nginxinc/nginx-unprivileged:1.27-alpine\n"
        "COPY --from=build /app/dist /usr/share/nginx/html\nUSER nginx\nCMD [\"nginx\"]\n"
    )

    assert lint_errors(staged) == []

    via_arg = "ARG BASE=evil/image\nFROM ${BASE}\nUSER app\nCMD [\"x\"]\n"

    assert any("build argument" in error for error in lint_errors(via_arg))


def test_java_template_prefers_spring_boot_fat_jar():

    dockerfile = render_dockerfile(strategy_for("java_gradle"))

    assert "grep -q '^BOOT-INF/'" in dockerfile
    assert 'if [ -z "$JAR" ]; then' in dockerfile
    assert lint_errors(dockerfile) == []


def test_node_template_installs_build_tools_for_native_modules():

    strategy = plan_strategy(analyze_runtime({
        "package.json": (
            '{"scripts": {"build": "tsc", "start": "node dist/a.js"},'
            ' "dependencies": {"express": "4", "sqlite3": "5"}}'
        ),
    }))

    dockerfile = render_dockerfile(strategy)
    builder = dockerfile.split("FROM ")[1]

    assert "apt-get install -y --no-install-recommends g++ make python3" in builder
    assert lint_errors(dockerfile) == []


def test_repair_prompt_shrinks_when_too_large():

    import groq
    import httpx

    request = httpx.Request("POST", "https://api.groq.com")
    too_large = groq.APIStatusError(
        "Request too large", response=httpx.Response(413, request=request), body=None
    )
    repaired = {"diagnosis": "d", "changes": ["c"], "dockerfile": VALID}

    llm, structured = fake_llm(too_large, repaired)

    attempt = failed_attempt()
    attempt["error_analysis"]["excerpt"] = "log line\n" * 2000
    state = base_state(
        attempts=[attempt],
        selected_files=[f"src/module_{index}.py" for index in range(500)],
    )

    result = make_dockerfile_generator_node(llm=llm, settings=make_settings())(state)

    assert result["current_generation"]["generated_by"] == "llm_repair"
    first, second = (call.args[0][1].content for call in structured.invoke.call_args_list)
    assert len(second) < len(first)
    assert first.count('"src/module_') == 300
    assert second.count('"src/module_') == 80
