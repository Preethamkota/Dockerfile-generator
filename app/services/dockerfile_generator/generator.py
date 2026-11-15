
import logging
from typing import Any, Callable

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import Settings, get_settings
from app.infrastructure.llm import (
    LLMError,
    LLMRequestTooLargeError,
    create_chat_model,
    invoke_structured_output,
)
from app.services.dockerfile_generator.linter import lint_dockerfile
from app.services.dockerfile_generator.prompt import (
    REPAIR_SYSTEM_PROMPT,
    build_repair_prompt,
)
from app.services.dockerfile_generator.schema import GeneratedDockerfile
from app.services.dockerfile_generator.templates import (
    render_dockerfile,
    render_dockerignore,
)
from app.services.environment_analyzer.components import (
    is_within,
    relative_to_root,
)
from app.services.strategy_planner.schema import BuildStrategy


logger = logging.getLogger(__name__)

STAGE_NAME = "dockerfile_generator"

RUNTIME_SUMMARY_KEYS = (
    "language", "framework", "application_kind", "runtime",
    "runtime_version", "package_manager", "install_command",
    "build_command", "build_output", "entrypoint", "start_command", "port",
    "system_packages", "suggested_system_packages", "notes",
)


# (files listed, build-log excerpt chars) tried in order when the
# provider rejects the repair prompt as too large.
REPAIR_CONTEXT_STEPS = ((300, 6000), (80, 3000), (20, 1500))


class DockerfileGenerationError(Exception):
    """A Dockerfile could not be produced."""


def summarize_runtime(runtime_config: dict[str, Any]) -> dict[str, Any]:
    """Compact runtime view (value + source) for the LLM."""

    summary = {}

    for key in RUNTIME_SUMMARY_KEYS:
        value = runtime_config.get(key)

        if isinstance(value, dict) and "value" in value:
            summary[key] = {"value": value["value"], "source": value.get("source")}
        elif value not in (None, [], ""):
            summary[key] = value

    summary["environment_variables"] = [
        variable["name"]
        for variable in runtime_config.get("environment_variables", [])
    ]

    return summary


def summarize_attempt(attempt: dict[str, Any]) -> dict[str, Any]:
    """Short attempt description for the repair prompt."""

    analysis = attempt.get("error_analysis") or {}

    return {
        "attempt_number": attempt.get("attempt_number"),
        "status": attempt.get("status"),
        "error_category": analysis.get("category"),
        "error_summary": analysis.get("summary"),
        "changes_made": (attempt.get("correction") or {}).get("changes", []),
    }


def generate_initial(strategy: BuildStrategy) -> dict[str, Any]:
    """Render the first attempt from the strategy template."""

    dockerfile = render_dockerfile(strategy)
    issues = lint_dockerfile(dockerfile)
    errors = [str(issue) for issue in issues if issue.severity == "error"]

    if errors:
        raise DockerfileGenerationError(
            "Template produced an invalid Dockerfile: " + "; ".join(errors)
        )

    return {
        "dockerfile": dockerfile,
        "dockerignore": render_dockerignore(strategy),
        "generated_by": "template",
        "lint_warnings": [str(issue) for issue in issues],
    }


def generate_repair(
    llm: BaseChatModel,
    strategy: dict[str, Any],
    runtime_config: dict[str, Any],
    files: list[str],
    attempts: list[dict[str, Any]],
    settings: Settings,
) -> dict[str, Any]:
    """Ask the LLM to repair the last failed Dockerfile."""

    last = attempts[-1]
    failure = last.get("error_analysis") or {}

    for index, (max_files, max_excerpt) in enumerate(REPAIR_CONTEXT_STEPS):

        trimmed = dict(failure)
        if trimmed.get("excerpt"):
            trimmed["excerpt"] = trimmed["excerpt"][-max_excerpt:]

        prompt = build_repair_prompt(
            strategy=strategy,
            runtime=summarize_runtime(runtime_config),
            files=files[:max_files],
            previous_attempts=[summarize_attempt(item) for item in attempts[:-1]],
            current_dockerfile=last.get("dockerfile", ""),
            failure=trimmed,
        )

        try:
            result, llm_attempts = invoke_structured_output(
                llm,
                GeneratedDockerfile,
                [SystemMessage(content=REPAIR_SYSTEM_PROMPT), HumanMessage(content=prompt)],
                max_attempts=settings.LLM_MAX_OUTPUT_ATTEMPTS,
                method=settings.LLM_STRUCTURED_OUTPUT_METHOD,
                rate_limit_retries=settings.LLM_RATE_LIMIT_RETRIES,
            )
            break

        except LLMRequestTooLargeError:
            if index == len(REPAIR_CONTEXT_STEPS) - 1:
                raise
            logger.warning("Repair prompt too large; reducing file list and log excerpt")

    return {
        "dockerfile": result.dockerfile,
        "dockerignore": (
            result.dockerignore.strip() + "\n"
            if result.dockerignore and result.dockerignore.strip()
            else last.get("dockerignore", "")
        ),
        "generated_by": "llm_repair",
        "lint_warnings": [
            str(issue) for issue in lint_dockerfile(result.dockerfile)
        ],
        "correction": {
            "diagnosis": result.diagnosis,
            "changes": result.changes,
            "model": settings.GROQ_MODEL,
            "llm_attempts": llm_attempts,
        },
    }


def build_context_files(state: dict, build_context: str) -> list[str]:

    return sorted(
        relative_to_root(path, build_context)
        for path in state.get("selected_files") or []
        if is_within(path, build_context)
    )


def make_dockerfile_generator_node(
    llm: BaseChatModel | None = None,
    settings: Settings | None = None,
) -> Callable[[dict], dict]:
    """
    LangGraph node producing the Dockerfile for the next attempt.

    Attempt 1 is rendered from the strategy template. Later attempts
    are LLM repairs of the previous failed Dockerfile.
    """

    def node(state: dict) -> dict:

        active_settings = settings or get_settings()
        attempts = state.get("attempts") or []
        attempt_number = len(attempts) + 1
        strategy_data = state.get("build_strategy") or {}

        try:
            if not attempts:
                generation = generate_initial(
                    BuildStrategy.model_validate(strategy_data)
                )
            else:
                generation = generate_repair(
                    llm or create_chat_model(active_settings),
                    strategy_data,
                    state.get("runtime_config") or {},
                    build_context_files(state, strategy_data.get("build_context", ".")),
                    attempts,
                    active_settings,
                )

        except (LLMError, DockerfileGenerationError, KeyError, ValueError) as error:

            logger.error("Dockerfile generation failed: %s", error)

            return {
                "status": "failed",
                "errors": [{
                    "stage": STAGE_NAME,
                    "error_type": type(error).__name__,
                    "message": str(error),
                    "retryable": getattr(error, "retryable", False),
                    "attempt_number": attempt_number,
                }],
            }

        logger.info(
            "Generated Dockerfile for attempt %d (%s)",
            attempt_number,
            generation["generated_by"],
        )

        return {
            "attempt_number": attempt_number,
            "dockerfile": generation["dockerfile"],
            "dockerignore": generation["dockerignore"],
            "current_generation": {
                "attempt_number": attempt_number,
                **{
                    key: value for key, value in generation.items()
                    if key not in ("dockerfile", "dockerignore")
                },
            },
        }

    return node
