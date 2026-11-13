
import logging
import re
import shutil
import time
from datetime import datetime, timezone
from typing import Callable, Literal

from app.core.config import Settings, get_settings
from app.services.docker_validator.context import (
    BuildContextError,
    prepare_build_context,
)
from app.services.docker_validator.evaluator import (
    ErrorAnalysis,
    analyze_build_failure,
    extract_excerpt,
    is_fixable_runtime_failure,
    known_fixes,
    validate_image,
)
from app.services.docker_validator.executor import DockerExecutor
from app.utils.redaction import redact_secrets


logger = logging.getLogger(__name__)

MAX_STORED_LOG_CHARS = 8000

# Application kinds expected to keep running after start.
LONG_RUNNING = {"server", "static_site", "worker"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def image_tag(project_id: str | None, attempt_number: int) -> str:
    safe = re.sub(r"[^a-z0-9_.-]", "", (project_id or "local").lower())[:40] or "local"
    return f"dfgen-{safe}:attempt-{attempt_number}"


def _smoke_failure(smoke: dict, kind: str) -> ErrorAnalysis | None:
    """Turn a smoke test result into a failure when the image is at fault."""

    status = smoke.get("status")
    logs = smoke.get("logs") or ""

    if status == "start_failed":
        return ErrorAnalysis(
            "runtime_startup", "Container failed to start",
            extract_excerpt(logs), True, known_fixes(logs),
        )

    if status == "exited_error" and kind in LONG_RUNNING and is_fixable_runtime_failure(logs):
        return ErrorAnalysis(
            "runtime_startup",
            "Container exited at start-up because of an image problem",
            extract_excerpt(logs), True, known_fixes(logs),
        )

    return None


def run_build_validation(
    state: dict,
    executor: DockerExecutor,
    settings: Settings,
) -> dict:
    """Build the image for the current attempt and validate it."""

    attempt_number = state.get("attempt_number") or 1
    strategy = state.get("build_strategy") or {}
    runtime = state.get("runtime_config") or {}
    tag = image_tag(state.get("project_id"), attempt_number)
    started_at = _now()
    started = time.monotonic()

    result = {
        "attempt_number": attempt_number,
        "image_tag": tag,
        "started_at": started_at,
        "success": False,
        "exit_code": None,
        "timed_out": False,
        "error_analysis": None,
        "image_validation": None,
        "smoke_test": None,
        "warnings": [],
        "logs_tail": "",
    }

    context_dir = None
    image_built = False

    try:
        context_dir = prepare_build_context(
            state["project_root"],
            strategy.get("build_context", "."),
            state.get("dockerfile") or "",
            state.get("dockerignore") or "",
            max_bytes=settings.DOCKER_MAX_CONTEXT_MB * 1024 * 1024,
            max_files=settings.DOCKER_MAX_CONTEXT_FILES,
        )

        build = executor.build(str(context_dir), tag)
        result["exit_code"] = build.returncode
        result["timed_out"] = build.timed_out
        result["logs_tail"] = redact_secrets(build.output[-MAX_STORED_LOG_CHARS:])

        if build.returncode != 0:
            result["error_analysis"] = analyze_build_failure(build.output).to_dict()
            return result

        image_built = True
        validation = validate_image(
            executor.inspect_image(tag), strategy.get("expose_port")
        )
        result["image_validation"] = validation
        result["warnings"] += validation["warnings"]

        if not validation["valid"]:
            result["error_analysis"] = ErrorAnalysis(
                "image_validation", "; ".join(validation["errors"]), "", True,
            ).to_dict()
            return result

        if settings.DOCKER_SMOKE_TEST:
            smoke = executor.smoke_test(tag)
            smoke_data = {
                "status": smoke.status,
                "exit_code": smoke.exit_code,
                "logs": redact_secrets(smoke.logs),
            }
            result["smoke_test"] = smoke_data

            failure = _smoke_failure(smoke_data, runtime.get("application_kind", "unknown"))

            if failure:
                result["error_analysis"] = failure.to_dict()
                return result

            if smoke.status == "exited_error":
                result["warnings"].append(
                    "Container exited during the smoke test, likely because "
                    "required environment variables or services were not "
                    "available (the test runs without network)"
                )

        result["success"] = True
        return result

    except BuildContextError as error:
        result["error_analysis"] = ErrorAnalysis(
            "context_error", str(error), "", False,
        ).to_dict()
        return result

    finally:
        result["duration_seconds"] = round(time.monotonic() - started, 2)
        result["finished_at"] = _now()

        if context_dir is not None:
            shutil.rmtree(context_dir, ignore_errors=True)

        if image_built and not settings.DOCKER_KEEP_IMAGES:
            executor.remove_image(tag)


def make_docker_build_node(
    executor: DockerExecutor | None = None,
    settings: Settings | None = None,
) -> Callable[[dict], dict]:

    def node(state: dict) -> dict:

        active_settings = settings or get_settings()
        active_executor = executor or DockerExecutor(active_settings)

        result = run_build_validation(state, active_executor, active_settings)

        logger.info(
            "Build attempt %d: %s in %.1fs",
            result["attempt_number"],
            "success" if result["success"] else (result["error_analysis"] or {}).get("category"),
            result["duration_seconds"],
        )

        return {"build_result": result}

    return node


BuildDecision = Literal["success", "retry", "give_up"]


def decide(build_result: dict, attempts_used: int, max_attempts: int) -> BuildDecision:

    if build_result.get("success"):
        return "success"

    analysis = build_result.get("error_analysis") or {}

    if not analysis.get("retryable", True):
        return "give_up"

    if attempts_used >= max_attempts:
        return "give_up"

    return "retry"


def make_build_evaluator_node(
    settings: Settings | None = None,
) -> Callable[[dict], dict]:
    """
    Record the attempt in the history and decide what happens next.
    """

    def node(state: dict) -> dict:

        active_settings = settings or get_settings()
        result = state.get("build_result") or {}
        generation = state.get("current_generation") or {}
        attempts_used = len(state.get("attempts") or []) + 1

        decision = decide(result, attempts_used, active_settings.MAX_BUILD_ATTEMPTS)

        attempt = {
            "attempt_number": result.get("attempt_number", attempts_used),
            "status": "success" if result.get("success") else "failed",
            "generated_by": generation.get("generated_by"),
            "dockerfile": state.get("dockerfile"),
            "dockerignore": state.get("dockerignore"),
            "duration_seconds": result.get("duration_seconds"),
            "exit_code": result.get("exit_code"),
            "timed_out": result.get("timed_out", False),
            "error_analysis": result.get("error_analysis"),
            "image_validation": result.get("image_validation"),
            "smoke_test": result.get("smoke_test"),
            "warnings": result.get("warnings", []),
            "logs_tail": result.get("logs_tail", ""),
            "correction": generation.get("correction"),
            "lint_warnings": generation.get("lint_warnings", []),
            "started_at": result.get("started_at"),
            "finished_at": result.get("finished_at"),
        }

        logger.info("Attempt %d decision: %s", attempt["attempt_number"], decision)

        update = {"attempts": [attempt], "build_decision": decision}

        if decision == "give_up":
            update["status"] = "failed"

        return update

    return node


def route_after_evaluation(state: dict) -> str:
    """Conditional edge after the build evaluator."""

    return {
        "success": "final_output",
        "retry": "dockerfile_generator",
    }.get(state.get("build_decision"), "error_output")
