
from unittest.mock import MagicMock, patch

from app.services.llm_analyzer.analyzer import (
    llm_analyzer_node
)
from app.services.llm_analyzer.schema import (
    ProjectAnalysis,
    RuntimeInfo,
    ExecutionInfo,
    Dependencies,
    BuildRequirements,
    DeploymentRequirements
)


def test_llm_analyzer_node():

    mock_result = ProjectAnalysis(
        project_name="test-api",
        project_summary="An Express REST API",
        project_type="backend",

        runtime=RuntimeInfo(
            language="JavaScript",
            runtime="Node.js",
            version="22"
        ),

        execution=ExecutionInfo(
            entrypoint="src/server.js",
            start_command="npm start",
            port=3000
        ),

        dependencies=Dependencies(
            production=["express"],
            development=["nodemon"]
        ),

        external_services=[],
        environment_variables=["PORT"],

        build_requirements=BuildRequirements(
            build_required=False
        ),

        deployment_requirements=DeploymentRequirements(
            install_dependencies=True,
            expose_ports=[3000],
            persistent_storage=False
        ),

        uncertainties=[]
    )

    mock_structured_llm = MagicMock()
    mock_structured_llm.invoke.return_value = mock_result

    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value = (
        mock_structured_llm
    )

    state = {
        "static_analysis": {
            "project_types": ["backend"],
            "languages": ["javascript"],
            "frameworks": ["express"],
            "entrypoints": ["src/server.js"],
            "build_tools": ["npm"]
        },

        "file_contents": {
            "package.json": '{"name": "test-api"}',
            "src/server.js": (
                "const express = require('express');"
            )
        }
    }

    with patch(
        "app.services.llm_analyzer.analyzer.create_chat_model",
        return_value=mock_llm
    ):

        result = llm_analyzer_node(state)

    assert "project_understanding" in result

    assert (
        result["project_understanding"]["project_type"]
        == "backend"
    )

    assert (
        result["project_understanding"]["runtime"]["runtime"]
        == "Node.js"
    )

    mock_llm.with_structured_output.assert_called_once()
    mock_structured_llm.invoke.assert_called_once()


# ------------------------------------------------------------------
# Node behaviour with injected dependencies
# ------------------------------------------------------------------

import groq
import httpx
import pytest

from app.core.config import Settings
from app.services.llm_analyzer.analyzer import make_llm_analyzer_node


VALID_ANALYSIS = {
    "project_name": "orders-api",
    "project_summary": "Order management API",
    "project_type": "api",
    "runtime": {"language": "Python", "runtime": "CPython"},
    "execution": {
        "entrypoint": "app/main.py",
        "start_command": "uvicorn app.main:app --host 0.0.0.0 --port 8000",
        "start_command_source": "static_analysis",
        "port": 8000,
        "port_source": "inferred",
    },
    "dependencies": {"production": ["fastapi", "uvicorn"]},
    "environment_variables": [{"name": "DATABASE_URL", "is_secret": True}],
    "build_requirements": {"build_required": False},
    "deployment_requirements": {"expose_ports": [8000]},
}

FASTAPI_STATE = {
    "project_name": "orders-api",
    "static_analysis": {
        "entrypoints": [{"file": "app/main.py", "language": "python"}],
        "build_tools": ["pip"],
    },
    "language_analysis": {"languages": ["Python"], "evidence": {}},
    "framework_analysis": {
        "frameworks": ["FastAPI"],
        "servers": ["Uvicorn"],
        "dependencies": ["fastapi", "uvicorn"],
        "dependency_evidence": {"fastapi": [{"file": "requirements.txt"}]},
    },
    "file_contents": {
        "requirements.txt": "fastapi\nuvicorn",
        "app/main.py": "from fastapi import FastAPI\napp = FastAPI()",
        ".env": "DATABASE_URL=postgres://user:secretpw@db/app",
    },
}


def make_settings(**overrides) -> Settings:
    return Settings(_env_file=None, GROQ_API_KEY="gsk_test", **overrides)


def fake_llm(*results):

    structured = MagicMock()
    structured.invoke.side_effect = list(results)

    llm = MagicMock()
    llm.with_structured_output.return_value = structured

    return llm, structured


def test_node_returns_validated_analysis_and_metadata():

    llm, _ = fake_llm(VALID_ANALYSIS)

    node = make_llm_analyzer_node(llm=llm, settings=make_settings())

    result = node(FASTAPI_STATE)

    understanding = result["project_understanding"]

    assert understanding["execution"]["port"] == 8000
    assert understanding["environment_variables"][0]["name"] == "DATABASE_URL"
    assert "errors" not in result

    metadata = result["llm_analysis_metadata"]

    assert metadata["attempts"] == 1
    assert metadata["model"] == make_settings().GROQ_MODEL
    assert metadata["context_summary"]["included_files"] == 2


def test_node_prompt_contains_metadata_but_not_secrets():

    llm, structured = fake_llm(VALID_ANALYSIS)

    make_llm_analyzer_node(llm=llm, settings=make_settings())(
        FASTAPI_STATE
    )

    messages = structured.invoke.call_args.args[0]
    user_prompt = messages[1].content

    assert "Do not generate a Dockerfile" in messages[0].content
    assert '"FastAPI"' in user_prompt
    assert '"Python"' in user_prompt
    assert "orders-api" in user_prompt
    # Evidence maps are not forwarded
    assert "dependency_evidence" not in user_prompt
    # .env content is withheld
    assert "secretpw" not in user_prompt


def test_node_reads_extractor_output_when_file_contents_missing():

    llm, structured = fake_llm(VALID_ANALYSIS)

    state = {
        "static_analysis": {"build_tools": ["npm"]},
        "extractor_output": {
            "contents": {"package.json": '{"name": "web"}'}
        },
    }

    result = make_llm_analyzer_node(llm=llm, settings=make_settings())(state)

    assert result["project_understanding"] is not None

    user_prompt = structured.invoke.call_args.args[0][1].content

    assert "package.json" in user_prompt


def test_node_retries_invalid_response_then_succeeds():

    llm, structured = fake_llm(
        {"project_type": "api"},
        VALID_ANALYSIS,
    )

    result = make_llm_analyzer_node(llm=llm, settings=make_settings())(
        FASTAPI_STATE
    )

    assert result["project_understanding"]["project_type"] == "api"
    assert result["llm_analysis_metadata"]["attempts"] == 2
    assert structured.invoke.call_count == 2


def test_node_reports_invalid_response_after_max_attempts():

    llm, structured = fake_llm(
        {"project_type": "api"},
        {"project_type": "api"},
        {"project_type": "api"},
    )

    settings = make_settings(LLM_MAX_OUTPUT_ATTEMPTS=3)

    result = make_llm_analyzer_node(llm=llm, settings=settings)(
        FASTAPI_STATE
    )

    assert result["project_understanding"] is None
    assert structured.invoke.call_count == 3

    error = result["errors"][0]

    assert error["stage"] == "llm_analyzer"
    assert error["error_type"] == "LLMResponseError"
    assert error["retryable"] is False


def test_node_reports_rate_limit():

    request = httpx.Request("POST", "https://api.groq.com")

    llm, _ = fake_llm(
        groq.RateLimitError(
            "rate limited",
            response=httpx.Response(429, request=request),
            body=None,
        )
    )

    result = make_llm_analyzer_node(
        llm=llm, settings=make_settings(LLM_RATE_LIMIT_RETRIES=0)
    )(FASTAPI_STATE)

    assert result["project_understanding"] is None
    assert result["errors"][0]["error_type"] == "LLMRateLimitError"
    assert result["errors"][0]["retryable"] is True


def test_node_reports_api_failure():

    request = httpx.Request("POST", "https://api.groq.com")

    llm, _ = fake_llm(groq.APIConnectionError(request=request))

    result = make_llm_analyzer_node(llm=llm, settings=make_settings())(
        FASTAPI_STATE
    )

    assert result["errors"][0]["error_type"] == "LLMInvocationError"


def test_node_reports_missing_configuration(monkeypatch):

    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    node = make_llm_analyzer_node(settings=Settings(_env_file=None))

    result = node(FASTAPI_STATE)

    assert result["project_understanding"] is None
    assert result["errors"][0]["error_type"] == "LLMConfigurationError"


@pytest.mark.parametrize(
    "state",
    [
        {},
        {"static_analysis": None, "file_contents": {"a.py": ""}},
        {"static_analysis": {}, "file_contents": {}},
        {"static_analysis": {"x": 1}, "file_contents": ["main.py"]},
    ],
)
def test_node_rejects_invalid_state_without_calling_llm(state):

    llm, structured = fake_llm(VALID_ANALYSIS)

    result = make_llm_analyzer_node(llm=llm, settings=make_settings())(state)

    assert result["project_understanding"] is None
    assert result["errors"][0]["error_type"] == "InvalidAnalyzerInputError"
    structured.invoke.assert_not_called()


def test_unexpected_exceptions_are_not_swallowed():

    llm, _ = fake_llm(RuntimeError("bug"))

    node = make_llm_analyzer_node(llm=llm, settings=make_settings())

    with pytest.raises(RuntimeError):
        node(FASTAPI_STATE)


def test_analyzer_shrinks_context_when_request_too_large():

    request = httpx.Request("POST", "https://api.groq.com")
    too_large = groq.APIStatusError(
        "Request too large", response=httpx.Response(413, request=request), body=None
    )

    llm, structured = fake_llm(too_large, too_large, VALID_ANALYSIS)

    state = dict(FASTAPI_STATE)
    state["file_contents"] = {
        **FASTAPI_STATE["file_contents"],
        **{f"pkg/module_{i}.py": "x = 1\n" * 2000 for i in range(10)},
    }

    result = make_llm_analyzer_node(llm=llm, settings=make_settings())(state)

    assert result["project_understanding"] is not None
    assert structured.invoke.call_count == 3
    assert result["llm_analysis_metadata"]["context_budget_chars"] == 12000  # third step

    sizes = [len(call.args[0][1].content) for call in structured.invoke.call_args_list]
    assert sizes[0] > sizes[1] > sizes[2]


def test_analyzer_gives_up_when_smallest_context_too_large():

    request = httpx.Request("POST", "https://api.groq.com")
    too_large = groq.APIStatusError(
        "Request too large", response=httpx.Response(413, request=request), body=None
    )

    llm, structured = fake_llm(too_large, too_large, too_large, too_large)

    result = make_llm_analyzer_node(llm=llm, settings=make_settings())(FASTAPI_STATE)

    assert structured.invoke.call_count == 4

    assert result["project_understanding"] is None
    assert result["errors"][0]["error_type"] == "LLMRequestTooLargeError"
