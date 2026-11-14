
from unittest.mock import MagicMock

import groq
import httpx
import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings
from app.infrastructure.llm import (
    LLMConfigurationError,
    LLMInvocationError,
    LLMRateLimitError,
    LLMResponseError,
    create_chat_model,
    invoke_structured_output,
)
from app.services.llm_analyzer.schema import ProjectAnalysis


REQUEST = httpx.Request("POST", "https://api.groq.com/openai/v1/chat")

MESSAGES = [SystemMessage(content="system"), HumanMessage(content="user")]

VALID_ANALYSIS = {
    "project_summary": "An API",
    "project_type": "api",
    "runtime": {"language": "Python"},
    "execution": {},
    "dependencies": {},
    "build_requirements": {},
    "deployment_requirements": {},
}


def status_error(error_class, status_code, message="error"):

    return error_class(
        message,
        response=httpx.Response(status_code, request=REQUEST),
        body=None,
    )


def mock_llm(*results):
    """Mock chat model whose structured runnable yields results in order."""

    structured = MagicMock()
    structured.invoke.side_effect = list(results)

    llm = MagicMock()
    llm.with_structured_output.return_value = structured

    return llm, structured


def raw_result(parsed=None, parsing_error=None):
    return {"raw": MagicMock(), "parsed": parsed, "parsing_error": parsing_error}


# ------------------------------------------------------------------
# create_chat_model
# ------------------------------------------------------------------

def test_missing_api_key_raises_configuration_error(monkeypatch):

    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    settings = Settings(_env_file=None)

    with pytest.raises(LLMConfigurationError, match="GROQ_API_KEY"):
        create_chat_model(settings)


def test_blank_model_raises_configuration_error():

    settings = Settings(
        _env_file=None,
        GROQ_API_KEY="gsk_test",
        GROQ_MODEL=" ",
    )

    with pytest.raises(LLMConfigurationError, match="GROQ_MODEL"):
        create_chat_model(settings)


def test_chat_model_uses_settings():

    settings = Settings(
        _env_file=None,
        GROQ_API_KEY="gsk_test",
        GROQ_MODEL="test-model",
        LLM_TIMEOUT_SECONDS=12,
        LLM_MAX_RETRIES=4,
    )

    model = create_chat_model(settings)

    assert model.model_name == "test-model"
    assert model.max_retries == 4
    assert model.request_timeout == 12


# ------------------------------------------------------------------
# invoke_structured_output
# ------------------------------------------------------------------

def test_valid_response_on_first_attempt():

    llm, structured = mock_llm(
        raw_result(parsed=ProjectAnalysis.model_validate(VALID_ANALYSIS))
    )

    result, attempts = invoke_structured_output(
        llm, ProjectAnalysis, MESSAGES
    )

    assert result.project_type == "api"
    assert attempts == 1

    llm.with_structured_output.assert_called_once_with(
        ProjectAnalysis,
        method="function_calling",
        include_raw=True,
    )


def test_plain_dict_response_is_validated():

    llm, _ = mock_llm(VALID_ANALYSIS)

    result, _ = invoke_structured_output(llm, ProjectAnalysis, MESSAGES)

    assert isinstance(result, ProjectAnalysis)


def test_parsing_error_is_retried_with_feedback():

    llm, structured = mock_llm(
        raw_result(parsing_error=ValueError("field required: runtime")),
        raw_result(parsed=ProjectAnalysis.model_validate(VALID_ANALYSIS)),
    )

    result, attempts = invoke_structured_output(
        llm, ProjectAnalysis, MESSAGES, max_attempts=2
    )

    assert attempts == 2
    assert result.project_type == "api"

    retry_messages = structured.invoke.call_args_list[1].args[0]

    assert len(retry_messages) == len(MESSAGES) + 1
    assert "field required: runtime" in retry_messages[-1].content


def test_invalid_dict_is_retried_then_fails():

    llm, structured = mock_llm(
        {"project_type": "api"},
        {"unexpected": True},
    )

    with pytest.raises(LLMResponseError, match="after 2 attempts"):
        invoke_structured_output(
            llm, ProjectAnalysis, MESSAGES, max_attempts=2
        )

    assert structured.invoke.call_count == 2


def test_none_response_is_rejected():

    llm, _ = mock_llm(raw_result(parsed=None))

    with pytest.raises(LLMResponseError):
        invoke_structured_output(
            llm, ProjectAnalysis, MESSAGES, max_attempts=1
        )


def test_unexpected_response_type_is_rejected():

    llm, _ = mock_llm("plain text, not JSON")

    with pytest.raises(LLMResponseError, match="str"):
        invoke_structured_output(
            llm, ProjectAnalysis, MESSAGES, max_attempts=1
        )


def test_rate_limit_is_not_retried_again():

    llm, structured = mock_llm(
        status_error(groq.RateLimitError, 429, "rate limited")
    )

    with pytest.raises(LLMRateLimitError) as error_info:
        invoke_structured_output(
            llm, ProjectAnalysis, MESSAGES, max_attempts=3
        )

    assert error_info.value.retryable is True
    assert structured.invoke.call_count == 1


def test_connection_error_raises_invocation_error():

    llm, _ = mock_llm(groq.APIConnectionError(request=REQUEST))

    with pytest.raises(LLMInvocationError):
        invoke_structured_output(llm, ProjectAnalysis, MESSAGES)


def test_server_error_raises_invocation_error():

    llm, _ = mock_llm(
        status_error(groq.InternalServerError, 503, "unavailable")
    )

    with pytest.raises(LLMInvocationError):
        invoke_structured_output(llm, ProjectAnalysis, MESSAGES)


def test_authentication_error_is_configuration_error():

    llm, _ = mock_llm(
        status_error(groq.AuthenticationError, 401, "invalid api key")
    )

    with pytest.raises(LLMConfigurationError):
        invoke_structured_output(llm, ProjectAnalysis, MESSAGES)


def test_failed_tool_call_is_treated_as_invalid_output():

    llm, structured = mock_llm(
        status_error(
            groq.BadRequestError,
            400,
            "tool_use_failed: Failed to call a function",
        ),
        raw_result(parsed=ProjectAnalysis.model_validate(VALID_ANALYSIS)),
    )

    _, attempts = invoke_structured_output(
        llm, ProjectAnalysis, MESSAGES, max_attempts=2
    )

    assert attempts == 2
    assert structured.invoke.call_count == 2


def test_other_bad_request_is_not_retried():

    llm, structured = mock_llm(
        status_error(groq.BadRequestError, 400, "context_length_exceeded")
    )

    with pytest.raises(LLMInvocationError):
        invoke_structured_output(
            llm, ProjectAnalysis, MESSAGES, max_attempts=2
        )

    assert structured.invoke.call_count == 1


def test_max_attempts_must_be_positive():

    llm, _ = mock_llm()

    with pytest.raises(ValueError):
        invoke_structured_output(
            llm, ProjectAnalysis, MESSAGES, max_attempts=0
        )


def test_request_too_large_is_classified():

    from app.infrastructure.llm import LLMRequestTooLargeError

    llm, structured = mock_llm(
        status_error(groq.APIStatusError, 413, "Request too large for model")
    )

    with pytest.raises(LLMRequestTooLargeError):
        invoke_structured_output(llm, ProjectAnalysis, MESSAGES, max_attempts=3)

    assert structured.invoke.call_count == 1


def test_context_length_bad_request_is_too_large():

    from app.infrastructure.llm import LLMRequestTooLargeError

    llm, _ = mock_llm(
        status_error(groq.BadRequestError, 400, "context_length_exceeded: reduce the length")
    )

    with pytest.raises(LLMRequestTooLargeError):
        invoke_structured_output(llm, ProjectAnalysis, MESSAGES)


def test_tpm_rate_limit_with_too_large_message():

    from app.infrastructure.llm import LLMRequestTooLargeError

    llm, _ = mock_llm(
        status_error(groq.RateLimitError, 429, "Request too large on tokens per minute (TPM)")
    )

    with pytest.raises(LLMRequestTooLargeError):
        invoke_structured_output(llm, ProjectAnalysis, MESSAGES)


def rate_limited(message="Rate limit reached. Please try again in 7.5s.", headers=None):
    return groq.RateLimitError(
        message,
        response=httpx.Response(429, request=REQUEST, headers=headers or {}),
        body=None,
    )


def test_rate_limit_waits_follow_retry_after_then_succeed():

    waits = []
    llm, structured = mock_llm(
        rate_limited(headers={"retry-after": "12"}),
        rate_limited(),
        raw_result(parsed=ProjectAnalysis.model_validate(VALID_ANALYSIS)),
    )

    result, attempts = invoke_structured_output(
        llm, ProjectAnalysis, MESSAGES,
        max_attempts=1, rate_limit_retries=3, sleep=waits.append,
    )

    assert result.project_type == "api"
    assert attempts == 1          # waits are not output attempts
    assert waits == [12.0, 8.0]   # header, then "try again in 7.5s" + 0.5
    assert structured.invoke.call_count == 3


def test_rate_limit_wait_is_capped_and_bounded():

    from app.infrastructure.llm import MAX_RATE_LIMIT_WAIT_SECONDS

    waits = []
    llm, structured = mock_llm(*[rate_limited("try again in 5m0s") for _ in range(3)])

    with pytest.raises(LLMRateLimitError):
        invoke_structured_output(
            llm, ProjectAnalysis, MESSAGES, rate_limit_retries=2, sleep=waits.append,
        )

    assert waits == [MAX_RATE_LIMIT_WAIT_SECONDS] * 2
    assert structured.invoke.call_count == 3


def test_rate_limit_for_request_larger_than_limit_is_too_large():

    from app.infrastructure.llm import LLMRequestTooLargeError

    waits = []
    llm, structured = mock_llm(rate_limited(
        "Rate limit reached on tokens per minute (TPM): Limit 8000, Used 1200, "
        "Requested 11000. Please try again in 31s."
    ))

    with pytest.raises(LLMRequestTooLargeError):
        invoke_structured_output(
            llm, ProjectAnalysis, MESSAGES, rate_limit_retries=3, sleep=waits.append,
        )

    assert waits == []
    assert structured.invoke.call_count == 1


def test_rate_limit_that_fits_still_waits():

    waits = []
    llm, _ = mock_llm(
        rate_limited("Limit 8000, Used 6000, Requested 7000. Please try again in 9s."),
        raw_result(parsed=ProjectAnalysis.model_validate(VALID_ANALYSIS)),
    )

    invoke_structured_output(
        llm, ProjectAnalysis, MESSAGES, rate_limit_retries=3, sleep=waits.append,
    )

    assert waits == [9.5]
