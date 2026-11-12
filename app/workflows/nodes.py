
import functools
import logging
import time
from typing import Callable

from app.services.framework_detector import analyze_dependencies
from app.services.language_detector import detect_languages
from app.services.project_scanner.extractor import extract_file_contents
from app.services.project_scanner.scanner import scan_project
from app.services.static_analyzer import analyze_static_project


logger = logging.getLogger(__name__)


def stage(name: str) -> Callable[[Callable[[dict], dict]], Callable[[dict], dict]]:
    """
    Wrap a node: record the current stage and log its duration.

    Unexpected exceptions propagate so LangGraph keeps the last
    checkpoint and the execution can be resumed.
    """

    def decorator(node: Callable[[dict], dict]) -> Callable[[dict], dict]:

        @functools.wraps(node)
        def wrapper(state: dict) -> dict:
            started = time.monotonic()
            logger.info("[%s] stage started: %s", state.get("project_id"), name)

            update = node(state) or {}

            logger.info(
                "[%s] stage finished: %s (%.2fs)",
                state.get("project_id"), name, time.monotonic() - started,
            )

            return {"current_stage": name, **update}

        return wrapper

    return decorator


def _failure(stage_name: str, error: Exception) -> dict:
    return {
        "status": "failed",
        "errors": [{
            "stage": stage_name,
            "error_type": type(error).__name__,
            "message": str(error),
            "retryable": False,
        }],
    }


# ------------------------------------------------------------------
# Deterministic analysis stages (existing modules)
# ------------------------------------------------------------------

def project_scanner_node(state: dict) -> dict:

    try:
        selected_files = scan_project(state["project_root"])
    except (OSError, KeyError) as error:
        return _failure("project_scanner", error)

    return {"status": "running", "selected_files": selected_files}


def content_extractor_node(state: dict) -> dict:

    try:
        output = extract_file_contents(
            state["project_root"], state.get("selected_files") or []
        )
    except OSError as error:
        return _failure("content_extractor", error)

    return {
        "file_contents": output["contents"],
        "extraction_summary": {
            "file_count": len(output["contents"]),
            "total_size": output["total_size"],
            "pending": output["pending"],
            "skipped": output["skipped"],
        },
    }


def _extractor_output(state: dict) -> dict:
    return {
        "contents": state.get("file_contents") or {},
        "skipped": (state.get("extraction_summary") or {}).get("skipped", {}),
    }


def language_detector_node(state: dict) -> dict:
    return {"language_analysis": detect_languages(_extractor_output(state))}


def framework_detector_node(state: dict) -> dict:
    return {"framework_analysis": analyze_dependencies(_extractor_output(state))}


def static_analyzer_node(state: dict) -> dict:
    return {
        "static_analysis": analyze_static_project(
            _extractor_output(state),
            state.get("framework_analysis") or {},
        )
    }


# ------------------------------------------------------------------
# Outputs
# ------------------------------------------------------------------

def _value(runtime: dict, key: str):
    item = runtime.get(key) or {}
    return item.get("value") if isinstance(item, dict) else item


def _run_instructions(strategy: dict, runtime: dict) -> str:

    context = strategy.get("build_context", ".")
    port = strategy.get("expose_port")
    lines = [f"docker build -t my-app {context}"]

    run = ["docker run --rm"]

    if port:
        run.append(f"-p {port}:{port}")

    for variable in runtime.get("environment_variables", []):
        if variable.get("required"):
            run.append(f"-e {variable['name']}=...")

    run.append("my-app")
    lines.append(" ".join(run))

    return "\n".join(lines)


def final_output_node(state: dict) -> dict:

    attempts = state.get("attempts") or []
    last = attempts[-1] if attempts else {}
    runtime = state.get("runtime_config") or {}
    strategy = state.get("build_strategy") or {}
    completeness = state.get("completeness_report") or {}

    warnings = list(last.get("warnings") or []) + list(last.get("lint_warnings") or [])
    warnings += [
        item["message"] for item in completeness.get("items", [])
        if item.get("status") == "defaulted"
        or (item.get("status") == "missing" and item.get("severity") == "non_critical")
    ]

    result = {
        "status": "success",
        "dockerfile": state.get("dockerfile"),
        "dockerignore": state.get("dockerignore"),
        "build_context": strategy.get("build_context", "."),
        "attempts_used": len(attempts),
        "image_validation": last.get("image_validation"),
        "smoke_test": last.get("smoke_test"),
        "summary": {
            "language": _value(runtime, "language"),
            "framework": _value(runtime, "framework"),
            "application_kind": runtime.get("application_kind"),
            "runtime_version": _value(runtime, "runtime_version"),
            "start_command": _value(runtime, "start_command"),
            "port": strategy.get("expose_port"),
            "strategy": strategy.get("strategy_name"),
            "base_image": strategy.get("runtime_image"),
            "builder_image": strategy.get("builder_image"),
        },
        "environment_variables": [
            {
                "name": variable["name"],
                "required": variable.get("required", False),
                "is_secret": variable.get("is_secret", False),
            }
            for variable in runtime.get("environment_variables", [])
        ],
        "runtime_requirements": completeness.get("runtime_requirements", []),
        "other_components": runtime.get("other_components", []),
        "warnings": warnings,
        "notes": strategy.get("notes", []),
        "run_instructions": _run_instructions(strategy, runtime),
    }

    return {"status": "completed", "final_result": result}


def error_output_node(state: dict) -> dict:

    attempts = state.get("attempts") or []
    errors = state.get("errors") or []
    last_attempt = attempts[-1] if attempts else None
    fatal = [error for error in errors if error.get("stage") != "llm_analyzer"]

    if last_attempt and last_attempt.get("status") == "failed":
        analysis = last_attempt.get("error_analysis") or {}
        stage_name = "docker_build_validator"
        if analysis.get("retryable", True) and len(attempts) > 1:
            reason = (
                f"The application could not be containerized with the "
                f"available information after {len(attempts)} build "
                f"attempts. Last error ({analysis.get('category')}): "
                f"{analysis.get('summary')}"
            )
        else:
            reason = (
                f"Docker build failed with a non-recoverable error "
                f"({analysis.get('category')}): {analysis.get('summary')}"
            )
        if fatal and fatal[-1].get("stage") == "dockerfile_generator":
            stage_name = "dockerfile_generator"
            reason = f"Dockerfile repair failed: {fatal[-1]['message']}"

    elif fatal:
        stage_name = fatal[-1].get("stage")
        reason = fatal[-1].get("message")

    else:
        stage_name = state.get("current_stage")
        reason = "Execution failed"

    result = {
        "status": "failed",
        "failed_stage": stage_name,
        "reason": reason,
        "errors": errors,
        "attempts_used": len(attempts),
        "last_dockerfile": state.get("dockerfile"),
        "last_error": (last_attempt or {}).get("error_analysis"),
        "completeness_report": state.get("completeness_report"),
    }

    return {"status": "failed", "final_result": result}
