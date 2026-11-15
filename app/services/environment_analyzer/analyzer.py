
import logging
from dataclasses import asdict
from typing import Any, Callable

from app.core.config import Settings, get_settings

from app.services.environment_analyzer.components import (
    component_contents,
    discover_components,
    relative_to_root,
    select_primary_component,
)
from app.services.environment_analyzer.env_vars import (
    detect_environment_variables,
    merge_llm_environment_variables,
)
from app.services.environment_analyzer.resolvers import (
    RESOLVERS,
    ResolverInput,
)
from app.services.environment_analyzer.schema import (
    RuntimeConfig,
    resolved,
)
from app.services.environment_analyzer.services import (
    detect_external_services,
    detect_system_packages,
    suggested_system_packages,
)
from app.services.environment_analyzer.versions import detect_runtime_version


logger = logging.getLogger(__name__)

STAGE_NAME = "runtime_analyzer"

RUNTIME_LANGUAGES = {
    "python": "Python",
    "node": "JavaScript",
    "java": "Java",
    "go": "Go",
}

# LLM runtime names -> runtime family, used when no manifest exists.
LLM_RUNTIME_HINTS = {
    "python": "python", "cpython": "python",
    "node": "node", "node.js": "node", "nodejs": "node",
    "javascript": "node", "typescript": "node",
    "java": "java", "jvm": "java", "kotlin": "java",
    "go": "go", "golang": "go",
}


def _llm_runtime(understanding: dict) -> str | None:

    runtime = understanding.get("runtime") or {}

    for key in ("runtime", "language"):
        value = str(runtime.get(key) or "").strip().lower()
        if value in LLM_RUNTIME_HINTS:
            return LLM_RUNTIME_HINTS[value]

    return None


def analyze_runtime(
    file_contents: dict[str, str],
    static_analysis: dict[str, Any] | None = None,
    project_understanding: dict[str, Any] | None = None,
    supported_stacks: list[str] | None = None,
) -> RuntimeConfig:
    """
    Determine how the application is built and run.

    Deterministic findings from project files take precedence over the
    LLM analysis, which in turn takes precedence over defaults. Every
    value records its source and confidence.
    """

    static_analysis = static_analysis or {}
    understanding = project_understanding or {}

    components = discover_components(file_contents)
    primary = select_primary_component(
        components,
        static_analysis.get("entrypoints", []),
        supported_stacks,
    )

    if primary is None or primary.runtime not in RESOLVERS:
        config = RuntimeConfig()
        runtime = _llm_runtime(understanding)

        if runtime:
            config.runtime = resolved(runtime, "llm", "LLM analysis")
            config.language = resolved(RUNTIME_LANGUAGES[runtime], "llm")

        config.notes.append(
            "No supported application manifest or entry point found"
        )
        return config

    files = {
        relative_to_root(path, primary.root): content
        for path, content in component_contents(
            file_contents, primary.root
        ).items()
    }

    # Static analysis paths are project-relative; rebase them.
    scoped_static = dict(static_analysis)
    scoped_static["entrypoints"] = [
        {**item, "file": relative_to_root(item["file"], primary.root)}
        for item in static_analysis.get("entrypoints", [])
        if item.get("file", "").startswith(
            "" if primary.root == "." else primary.root + "/"
        )
    ]

    output = RESOLVERS[primary.runtime](
        ResolverInput(
            component=primary,
            files=files,
            llm=understanding,
            static_analysis=scoped_static,
        )
    )

    version = detect_runtime_version(
        primary.runtime,
        files,
        ".",
        (understanding.get("runtime") or {}).get("version"),
    )

    variables = merge_llm_environment_variables(
        detect_environment_variables(files),
        understanding.get("environment_variables", []),
    )

    dependencies = primary.framework_analysis.get("dependencies", [])

    services = detect_external_services(
        dependencies,
        understanding.get("external_services", []),
    )

    system_packages = detect_system_packages(dependencies, primary.runtime)

    suggested_packages = suggested_system_packages(
        (understanding.get("dependencies") or {}).get("system_packages", []),
        system_packages,
    )

    fields = asdict(output)
    fields.pop("runtime")

    config = RuntimeConfig(
        language=resolved(
            RUNTIME_LANGUAGES[primary.runtime],
            "configuration" if primary.manifests else "source_code",
            ", ".join(primary.manifests) or "entry file",
        ),
        runtime=resolved(
            primary.runtime,
            "configuration" if primary.manifests else "source_code",
        ),
        runtime_version=version,
        app_root=primary.root,
        environment_variables=variables,
        external_services=services,
        system_packages=system_packages,
        suggested_system_packages=suggested_packages,
        other_components=[
            f"{component.root} ({component.runtime})"
            for component in components
            if component is not primary
        ],
        **fields,
    )

    if config.other_components:
        config.notes.append(
            f"Multiple components found; containerizing "
            f"'{primary.root}' ({primary.runtime})"
        )

    return config


def make_runtime_analyzer_node(
    settings: Settings | None = None,
) -> Callable[[dict], dict]:
    """LangGraph node factory: resolve runtime configuration."""

    def node(state: dict) -> dict:
        active = settings or get_settings()
        return _run_runtime_analyzer(state, active.SUPPORTED_STACKS)

    return node


def runtime_analyzer_node(state: dict) -> dict:
    """LangGraph node: resolve runtime configuration."""

    return make_runtime_analyzer_node()(state)


def _run_runtime_analyzer(state: dict, supported_stacks: list[str]) -> dict:

    file_contents = state.get("file_contents") or {}

    config = analyze_runtime(
        file_contents=file_contents,
        static_analysis=state.get("static_analysis"),
        project_understanding=state.get("project_understanding"),
        supported_stacks=supported_stacks,
    )

    logger.info(
        "Runtime resolved: runtime=%s version=%s start=%s (%s)",
        config.runtime.value,
        config.runtime_version.value,
        config.start_command.value,
        config.start_command.source,
    )

    return {"runtime_config": config.model_dump()}
