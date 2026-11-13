
import logging
import re
import time
from typing import Any, Callable, TypeVar

import groq
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings


logger = logging.getLogger(__name__)

SchemaT = TypeVar("SchemaT", bound=BaseModel)

MAX_ERROR_FEEDBACK_CHARS = 2000


class LLMError(Exception):
    """Base class for LLM integration errors."""

    retryable: bool = False


class LLMConfigurationError(LLMError):
    """Required LLM configuration is missing or invalid."""


class LLMInvocationError(LLMError):
    """The LLM provider could not be reached or returned an API error."""

    retryable = True


class LLMRateLimitError(LLMInvocationError):
    """The provider rate limit was exceeded after client-side retries."""


class LLMRequestTooLargeError(LLMInvocationError):
    """The prompt exceeds the model context or the per-request token limit."""


class LLMResponseError(LLMError):
    """The LLM response could not be validated against the schema."""


def create_chat_model(settings: Settings | None = None) -> BaseChatModel:
    """
    Create a configured Groq chat model.

    Raises:
        LLMConfigurationError: If the API key or model is missing.
    """

    settings = settings or get_settings()

    api_key = (
        settings.GROQ_API_KEY.get_secret_value()
        if settings.GROQ_API_KEY else ""
    )

    if not api_key.strip():
        raise LLMConfigurationError(
            "GROQ_API_KEY is not configured"
        )

    if not settings.GROQ_MODEL.strip():
        raise LLMConfigurationError(
            "GROQ_MODEL is not configured"
        )

    # Imported lazily so that modules depending on this file can be
    # imported (and tested) without constructing a provider client.
    from langchain_groq import ChatGroq

    return ChatGroq(
        model=settings.GROQ_MODEL,
        temperature=settings.LLM_TEMPERATURE,
        api_key=api_key,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        max_retries=settings.LLM_MAX_RETRIES,
    )


def _is_invalid_generation(error: groq.BadRequestError) -> bool:
    """
    Groq rejects malformed tool calls / JSON generations with a 400
    error. These are model output failures, not request failures.
    """

    message = str(error).lower()

    return any(
        marker in message
        for marker in (
            "tool_use_failed",
            "json_validate_failed",
            "failed to generate",
        )
    )


TOO_LARGE_MARKERS = (
    "request too large",
    "context_length_exceeded",
    "maximum context length",
    "reduce the length",
    "too many tokens",
)


# e.g. "tokens per minute (TPM): Limit 8000, Used 3200, Requested 11000"
LIMIT_REQUESTED = re.compile(r"Limit\s+(\d+),.*?Requested\s+(\d+)", re.IGNORECASE | re.DOTALL)


def _is_request_too_large(error: groq.APIStatusError) -> bool:
    """
    413s, context-length errors and rate limits where the request alone
    exceeds the limit: waiting and retrying the same prompt cannot work.
    """

    message = str(error)

    if error.status_code == 413 or any(
        marker in message.lower() for marker in TOO_LARGE_MARKERS
    ):
        return True

    match = LIMIT_REQUESTED.search(message)

    return bool(match) and int(match.group(2)) > int(match.group(1))


MAX_RATE_LIMIT_WAIT_SECONDS = 65.0
DEFAULT_RATE_LIMIT_WAIT_SECONDS = 20.0
TRY_AGAIN = re.compile(r"try again in (?:(\d+)m)?([\d.]+)s", re.IGNORECASE)


def _rate_limit_wait(error: groq.APIStatusError) -> float:
    """Seconds to wait, from retry-after headers or the error message."""

    headers = getattr(error.response, "headers", {}) or {}

    for name, scale in (("retry-after-ms", 0.001), ("retry-after", 1.0)):
        try:
            if headers.get(name):
                return min(float(headers[name]) * scale, MAX_RATE_LIMIT_WAIT_SECONDS)
        except ValueError:
            pass

    match = TRY_AGAIN.search(str(error))

    if match:
        seconds = int(match.group(1) or 0) * 60 + float(match.group(2))
        return min(seconds + 0.5, MAX_RATE_LIMIT_WAIT_SECONDS)

    return DEFAULT_RATE_LIMIT_WAIT_SECONDS


def _coerce_result(result: Any, schema: type[SchemaT]) -> SchemaT:
    """
    Convert a structured-output result into a validated schema instance.

    Supports results produced with include_raw=True
    ({"raw", "parsed", "parsing_error"}), schema instances,
    other Pydantic models and plain dictionaries.
    """

    if isinstance(result, dict) and "parsing_error" in result:

        if result.get("parsing_error") is not None:
            raise LLMResponseError(str(result["parsing_error"]))

        result = result.get("parsed")

    if result is None:
        raise LLMResponseError("The model returned no structured output")

    if isinstance(result, schema):
        return result

    if isinstance(result, BaseModel):
        result = result.model_dump()

    if not isinstance(result, dict):
        raise LLMResponseError(
            f"Unexpected structured output type: "
            f"{type(result).__name__}"
        )

    try:
        return schema.model_validate(result)

    except ValidationError as error:
        raise LLMResponseError(str(error)) from error


def _with_error_feedback(
    messages: list[BaseMessage],
    error: str,
) -> list[BaseMessage]:

    feedback = error[:MAX_ERROR_FEEDBACK_CHARS]

    return [
        *messages,
        HumanMessage(
            content=(
                "Your previous response could not be validated against "
                "the required schema.\n\n"
                f"Validation error:\n{feedback}\n\n"
                "Return a corrected response that strictly matches "
                "the schema."
            )
        ),
    ]


def invoke_structured_output(
    llm: BaseChatModel,
    schema: type[SchemaT],
    messages: list[BaseMessage],
    max_attempts: int = 2,
    method: str = "function_calling",
    rate_limit_retries: int = 0,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[SchemaT, int]:
    """
    Invoke an LLM and validate its response against a Pydantic schema.

    Invalid responses are retried with the validation error fed back
    to the model, up to max_attempts in total. Transport errors are
    retried inside the provider client. Rate limits are additionally
    waited out (following retry-after) up to rate_limit_retries times;
    these waits do not count as attempts.

    Returns:
        The validated schema instance and the number of attempts used.

    Raises:
        LLMRequestTooLargeError, LLMRateLimitError, LLMInvocationError,
        LLMResponseError
    """

    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    structured_llm = llm.with_structured_output(
        schema,
        method=method,
        include_raw=True,
    )

    attempt_messages = list(messages)
    last_error = "Unknown error"
    rate_limit_waits = 0
    attempt = 0

    while attempt < max_attempts:

        attempt += 1

        try:
            result = structured_llm.invoke(attempt_messages)
            return _coerce_result(result, schema), attempt

        except LLMResponseError as error:
            last_error = str(error)

        except groq.APIStatusError as error:

            if _is_request_too_large(error):
                raise LLMRequestTooLargeError(
                    "LLM request exceeds the provider token limit"
                ) from error

            if isinstance(error, groq.RateLimitError):

                if rate_limit_waits < rate_limit_retries:
                    rate_limit_waits += 1
                    wait = _rate_limit_wait(error)
                    logger.warning(
                        "LLM rate limit hit; waiting %.1fs (%d/%d)",
                        wait, rate_limit_waits, rate_limit_retries,
                    )
                    sleep(wait)
                    attempt -= 1
                    continue

                raise LLMRateLimitError(
                    "LLM provider rate limit exceeded"
                ) from error

            if isinstance(error, (groq.AuthenticationError, groq.PermissionDeniedError)):
                raise LLMConfigurationError(
                    "LLM provider rejected the configured credentials"
                ) from error

            if not (isinstance(error, groq.BadRequestError) and _is_invalid_generation(error)):
                raise LLMInvocationError(
                    f"LLM provider error ({error.status_code}): {type(error).__name__}"
                ) from error

            last_error = str(error)

        except groq.APIError as error:
            raise LLMInvocationError(
                f"LLM provider error: {type(error).__name__}"
            ) from error

        logger.warning(
            "Invalid structured output for %s (attempt %d/%d)",
            schema.__name__,
            attempt,
            max_attempts,
        )

        attempt_messages = _with_error_feedback(messages, last_error)

    raise LLMResponseError(
        f"No valid {schema.__name__} after {max_attempts} attempts: "
        f"{last_error[:MAX_ERROR_FEEDBACK_CHARS]}"
    )
