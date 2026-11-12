
import logging
from typing import Any, Callable

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings, get_settings
from app.infrastructure.llm import (
    LLMError,
    create_chat_model,
    invoke_structured_output,
)
from app.services.llm_analyzer.schema import ProjectAnalysis
from app.services.llm_analyzer.context_builder import (
    build_llm_context
)
from app.services.llm_analyzer.prompt import (
    SYSTEM_PROMPT,
    build_user_prompt
)


logger = logging.getLogger(__name__)

STAGE_NAME = "llm_analyzer"

# Framework detector keys forwarded to the LLM as project metadata.
# Evidence maps are left out to keep the context small.
FRAMEWORK_METADATA_KEYS = (
    "frameworks",
    "servers",
    "libraries",
    "ui_libraries",
    "language_tooling",
    "build_tools",
    "testing_tools",
    "dependencies",
)


class InvalidAnalyzerInputError(LLMError):
    """The graph state does not contain usable analyzer input."""


def build_project_metadata(state: dict) -> dict[str, Any]:
    """Collect detector outputs from the graph state."""

    metadata = {}

    if state.get("project_name"):
        metadata["project_name"] = state["project_name"]

    language_analysis = state.get("language_analysis") or {}

    if language_analysis.get("languages"):
        metadata["languages"] = language_analysis["languages"]

    framework_analysis = state.get("framework_analysis") or {}

    for key in FRAMEWORK_METADATA_KEYS:
        if framework_analysis.get(key):
            metadata[key] = framework_analysis[key]

    return metadata


def _get_file_contents(state: dict) -> dict[str, str]:

    file_contents = state.get("file_contents")

    if file_contents is None:
        file_contents = (
            state.get("extractor_output") or {}
        ).get("contents", {})

    if not isinstance(file_contents, dict):
        raise InvalidAnalyzerInputError(
            "file_contents must be a mapping of path to content"
        )

    return file_contents


def analyze_project(
    static_analysis: dict[str, Any],
    file_contents: dict[str, str],
    llm: BaseChatModel,
    project_metadata: dict[str, Any] | None = None,
    settings: Settings | None = None,
) -> tuple[ProjectAnalysis, dict[str, Any]]:
    """
    Run the LLM analysis and return the validated result together
    with metadata about the request (attempts, context statistics).
    """

    settings = settings or get_settings()

    context = build_llm_context(
        static_analysis=static_analysis,
        file_contents=file_contents,
        project_metadata=project_metadata,
        max_file_chars=settings.LLM_CONTEXT_MAX_FILE_CHARS,
        max_total_chars=settings.LLM_CONTEXT_MAX_TOTAL_CHARS,
    )

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=build_user_prompt(context)),
    ]

    analysis, attempts = invoke_structured_output(
        llm,
        ProjectAnalysis,
        messages,
        max_attempts=settings.LLM_MAX_OUTPUT_ATTEMPTS,
        method=settings.LLM_STRUCTURED_OUTPUT_METHOD,
    )

    metadata = {
        "model": settings.GROQ_MODEL,
        "attempts": attempts,
        "context_summary": context["context_summary"],
    }

    return analysis, metadata


def make_llm_analyzer_node(
    llm: BaseChatModel | None = None,
    settings: Settings | None = None,
) -> Callable[[dict], dict]:
    """
    Create a LangGraph node with an injected LLM and settings.

    When llm is None, a Groq model is created from the settings on
    each invocation.
    """

    def node(state: dict) -> dict:

        try:
            static_analysis = state.get("static_analysis")

            if not isinstance(static_analysis, dict):
                raise InvalidAnalyzerInputError(
                    "static_analysis is missing from the graph state"
                )

            file_contents = _get_file_contents(state)

            if not static_analysis and not file_contents:
                raise InvalidAnalyzerInputError(
                    "No project content available for analysis"
                )

            chat_model = llm or create_chat_model(settings)

            analysis, metadata = analyze_project(
                static_analysis=static_analysis,
                file_contents=file_contents,
                llm=chat_model,
                project_metadata=build_project_metadata(state),
                settings=settings,
            )

        except LLMError as error:

            logger.error(
                "LLM analysis failed: %s: %s",
                type(error).__name__,
                error,
            )

            return {
                "project_understanding": None,
                "errors": [{
                    "stage": STAGE_NAME,
                    "error_type": type(error).__name__,
                    "message": str(error),
                    "retryable": error.retryable,
                }],
            }

        logger.info(
            "LLM analysis completed in %d attempt(s) using %d file(s)",
            metadata["attempts"],
            metadata["context_summary"]["included_files"],
        )

        return {
            "project_understanding": analysis.model_dump(),
            "llm_analysis_metadata": metadata,
        }

    return node


def llm_analyzer_node(state: dict) -> dict:
    """
    Analyze the project using an LLM and return
    structured project understanding.
    """

    return make_llm_analyzer_node()(state)
