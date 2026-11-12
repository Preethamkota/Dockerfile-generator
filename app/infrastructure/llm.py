
import logging
from typing import Any, TypeVar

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
) -> tuple[SchemaT, int]:
    """
    Invoke an LLM and validate its response against a Pydantic schema.

    Invalid responses are retried with the validation error fed back
    to the model, up to max_attempts in total. Transport errors and
    rate limits are retried inside the provider client and are not
    retried again here.

    Returns:
        The validated schema instance and the number of attempts used.

    Raises:
        LLMRateLimitError, LLMInvocationError, LLMResponseError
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

    for attempt in range(1, max_attempts + 1):

        try:
            result = structured_llm.invoke(attempt_messages)
            return _coerce_result(result, schema), attempt

        except LLMResponseError as error:
            last_error = str(error)

        except groq.RateLimitError as error:
            raise LLMRateLimitError(
                "LLM provider rate limit exceeded"
            ) from error

        except groq.BadRequestError as error:

            if not _is_invalid_generation(error):
                raise LLMInvocationError(
                    f"LLM request rejected: {error}"
                ) from error

            last_error = str(error)

        except (groq.AuthenticationError, groq.PermissionDeniedError) as error:
            raise LLMConfigurationError(
                "LLM provider rejected the configured credentials"
            ) from error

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
