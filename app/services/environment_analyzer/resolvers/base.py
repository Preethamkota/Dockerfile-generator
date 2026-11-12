
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from app.services.environment_analyzer.components import Component
from app.services.environment_analyzer.schema import ResolvedValue, resolved


MAX_LLM_COMMAND_LENGTH = 300

TEST_PARTS = {"test", "tests", "__tests__", "spec", "examples", "docs"}


@dataclass
class ResolverInput:
    """Inputs for a runtime resolver, scoped to one component."""

    component: Component
    # Paths relative to the component root
    files: dict[str, str]
    llm: dict[str, Any] = field(default_factory=dict)
    static_analysis: dict[str, Any] = field(default_factory=dict)

    def llm_value(self, *keys: str) -> Any:
        value: Any = self.llm

        for key in keys:
            if not isinstance(value, dict):
                return None
            value = value.get(key)

        return value


@dataclass
class ResolverOutput:
    """Fields of RuntimeConfig produced by a language resolver."""

    runtime: str
    framework: ResolvedValue
    application_kind: str
    package_manager: ResolvedValue
    dependency_files: list[str]
    install_command: ResolvedValue
    build_command: ResolvedValue
    build_output: ResolvedValue
    entrypoint: ResolvedValue
    start_command: ResolvedValue
    port: ResolvedValue
    install_requires_source: bool = False
    has_wrapper_script: bool = False
    notes: list[str] = field(default_factory=list)


def find_file(files: dict, *names: str) -> str | None:
    """Return the first top-level file matching one of the names."""

    lowered = {path.lower(): path for path in files}

    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]

    return None


def is_test_path(path: str) -> bool:
    return any(
        part.lower() in TEST_PARTS
        for part in PurePosixPath(path).parts[:-1]
    ) or PurePosixPath(path).name.startswith("test_")


def source_files(files: dict, *extensions: str) -> list[str]:
    """Non-test source files, shallowest first."""

    return sorted(
        (
            path for path in files
            if PurePosixPath(path).suffix in extensions
            and not is_test_path(path)
        ),
        key=lambda path: (len(PurePosixPath(path).parts), path),
    )


def first_match(
    files: dict,
    paths: list[str],
    pattern: re.Pattern,
) -> tuple[str, re.Match] | None:

    for path in paths:
        match = pattern.search(files[path])
        if match:
            return path, match

    return None


def valid_port(value: Any) -> int | None:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None

    return port if 1 <= port <= 65535 else None


def llm_port(data: ResolverInput) -> ResolvedValue | None:

    port = valid_port(data.llm_value("execution", "port"))

    if port:
        return resolved(port, "llm", "LLM analysis")

    return None


def llm_start_command(data: ResolverInput) -> ResolvedValue | None:
    """Accept an LLM start command only if it is a sane single line."""

    command = data.llm_value("execution", "start_command")

    if not isinstance(command, str):
        return None

    command = command.strip()

    if (
        not command
        or "\n" in command
        or len(command) > MAX_LLM_COMMAND_LENGTH
    ):
        return None

    return resolved(command, "llm", "LLM analysis")


def static_start_candidate(
    data: ResolverInput,
    prefix: str,
) -> ResolvedValue | None:

    for candidate in data.static_analysis.get("startup_commands", []):
        command = candidate.get("command", "")
        if command.startswith(prefix):
            return resolved(
                command,
                "static_analysis",
                candidate.get("reason"),
                confidence=candidate.get("confidence", "medium"),
            )

    return None
