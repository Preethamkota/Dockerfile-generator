
import logging
from typing import Callable, Literal

from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.services.environment_analyzer.schema import (
    ResolvedValue,
    RuntimeConfig,
)
from app.services.environment_analyzer.stacks import stack_for


STACK_LABELS = {
    "python": "Python",
    "express": "Express",
    "spring_boot": "Spring Boot",
    "static_site": "Static frontend",
    "nextjs": "Next.js",
    "node": "Node.js (non-Express)",
    "java": "Java (non-Spring Boot)",
    "go": "Go",
}


logger = logging.getLogger(__name__)

Severity = Literal["critical", "non_critical", "optional"]
Status = Literal["present", "defaulted", "missing"]


class CompletenessItem(BaseModel):
    check: str
    status: Status
    severity: Severity
    message: str
    source: str | None = None


class CompletenessReport(BaseModel):
    is_sufficient: bool
    items: list[CompletenessItem] = Field(default_factory=list)
    critical_missing: list[str] = Field(default_factory=list)
    non_critical_missing: list[str] = Field(default_factory=list)
    optional_missing: list[str] = Field(default_factory=list)
    defaults_applied: list[str] = Field(default_factory=list)
    runtime_requirements: list[str] = Field(
        default_factory=list,
        description="Things the operator must supply when running the image.",
    )
    summary: str = ""


class _Checks:
    """Accumulates check results."""

    def __init__(self):
        self.items: list[CompletenessItem] = []

    def add(self, check, status, severity, message, source=None):
        self.items.append(
            CompletenessItem(
                check=check,
                status=status,
                severity=severity,
                message=message,
                source=source,
            )
        )

    def value(self, check, value: ResolvedValue, severity, label, default_ok=True):
        """Record a resolved value as present, defaulted or missing."""

        if not value.is_known:
            self.add(check, "missing", severity, f"{label} could not be determined")
        elif value.source == "default":
            self.add(
                check,
                "defaulted" if default_ok else "missing",
                "non_critical" if default_ok else severity,
                f"{label} not declared; using default '{value.value}'"
                + (f" ({value.evidence})" if value.evidence else ""),
                "default",
            )
        else:
            self.add(
                check, "present", severity,
                f"{label}: {value.value}", value.source,
            )


def check_completeness(
    config: RuntimeConfig,
    supported_runtimes: set[str],
    llm_available: bool = True,
    supported_stacks: list[str] | None = None,
) -> CompletenessReport:
    """
    Decide whether enough is known to generate a reliable Dockerfile.

    Only critical gaps block generation. Values with documented
    defaults are reported but never block it.
    """

    checks = _Checks()
    runtime = config.runtime.value
    kind = config.application_kind

    # Runtime
    if runtime is None:
        checks.add(
            "runtime", "missing", "critical",
            "Programming language / runtime could not be identified",
        )
    elif runtime not in supported_runtimes:
        checks.add(
            "runtime", "missing", "critical",
            f"Runtime '{runtime}' has no supported build strategy",
            config.runtime.source,
        )
    else:
        checks.value("runtime", config.runtime, "critical", "Runtime")
        checks.value(
            "runtime_version", config.runtime_version,
            "non_critical", "Runtime version",
        )

    stack = stack_for(runtime, config.framework.value, kind)

    if supported_stacks and runtime is not None and stack not in supported_stacks:
        checks.add(
            "stack", "missing", "critical",
            f"{STACK_LABELS.get(stack, stack)} projects are not supported; "
            "supported: "
            + ", ".join(STACK_LABELS.get(item, item) for item in supported_stacks),
        )

    # Dependencies
    if config.install_command.is_known:
        checks.add(
            "dependencies", "present", "non_critical",
            f"Dependencies installed with: {config.install_command.value}",
            config.install_command.source,
        )
    elif runtime is not None:
        checks.add(
            "dependencies", "missing", "non_critical",
            "No dependency manifest found; no dependencies will be installed",
        )

    # Build
    if kind == "static_site" or runtime == "java":
        checks.value("build_command", config.build_command, "critical", "Build command")
    elif config.build_command.is_known:
        checks.value("build_command", config.build_command, "optional", "Build command")

    if kind == "static_site":
        checks.value("build_output", config.build_output, "critical", "Build output directory")

    # Entry point and start command
    if kind != "static_site":
        checks.value("start_command", config.start_command, "critical", "Start command")

        if config.entrypoint.is_known:
            checks.value("entrypoint", config.entrypoint, "optional", "Entry point")
        else:
            checks.add(
                "entrypoint", "missing",
                "optional" if config.start_command.is_known else "critical",
                "Entry point file not identified",
            )

    # Application type
    if kind == "unknown":
        checks.add(
            "application_kind", "missing", "non_critical",
            "Application type unknown; no port will be exposed unless detected",
        )

    # Port
    if kind in ("server", "static_site"):
        checks.value("port", config.port, "non_critical", "Application port")
    elif config.port.is_known:
        checks.value("port", config.port, "optional", "Application port")
    else:
        checks.add(
            "port", "missing", "optional",
            "No listening port detected (not required for this application type)",
        )

    # Runtime environment
    requirements = []

    required_variables = [
        variable.name for variable in config.environment_variables
        if variable.required
    ]

    if required_variables:
        requirements.append(
            "Environment variables: " + ", ".join(required_variables)
        )
        checks.add(
            "environment_variables", "present", "non_critical",
            "Required at runtime (not baked into the image): "
            + ", ".join(required_variables),
        )
    else:
        checks.add(
            "environment_variables", "present", "optional",
            f"{len(config.environment_variables)} environment variable(s), "
            "none strictly required",
        )

    if config.external_services:
        names = [service.name for service in config.external_services]
        requirements.append("External services: " + ", ".join(names))
        checks.add(
            "external_services", "present", "optional",
            "Must be reachable at runtime: " + ", ".join(names),
        )

    if not llm_available:
        checks.add(
            "llm_analysis", "missing", "non_critical",
            "LLM analysis unavailable; results are based on static "
            "analysis only",
        )

    items = checks.items

    def names(severity, statuses=("missing",)):
        return [
            item.check for item in items
            if item.severity == severity and item.status in statuses
        ]

    critical = names("critical")
    report = CompletenessReport(
        is_sufficient=not critical,
        items=items,
        critical_missing=critical,
        non_critical_missing=names("non_critical"),
        optional_missing=names("optional"),
        defaults_applied=[
            item.check for item in items if item.status == "defaulted"
        ],
        runtime_requirements=requirements,
    )

    report.summary = (
        "Sufficient information to generate a Dockerfile"
        if report.is_sufficient
        else "Cannot generate a reliable Dockerfile; missing: "
        + "; ".join(
            item.message for item in items
            if item.severity == "critical" and item.status == "missing"
        )
    )

    return report


def make_completeness_checker_node(
    settings: Settings | None = None,
) -> Callable[[dict], dict]:
    """LangGraph node factory: produce the completeness report."""

    def node(state: dict) -> dict:
        active = settings or get_settings()
        return _run_completeness_checker(state, active.SUPPORTED_STACKS)

    return node


def completeness_checker_node(state: dict) -> dict:
    """LangGraph node: produce the completeness report."""

    return make_completeness_checker_node()(state)


def _run_completeness_checker(state: dict, supported_stacks: list[str]) -> dict:

    from app.services.strategy_planner.planner import STRATEGY_PLANNERS

    config = RuntimeConfig.model_validate(state.get("runtime_config") or {})

    report = check_completeness(
        config,
        supported_runtimes=set(STRATEGY_PLANNERS),
        llm_available=state.get("project_understanding") is not None,
        supported_stacks=supported_stacks,
    )

    logger.info("Completeness: %s", report.summary)

    update = {"completeness_report": report.model_dump()}

    if not report.is_sufficient:
        update["status"] = "failed"
        update["errors"] = [{
            "stage": "completeness_checker",
            "error_type": "InsufficientInformation",
            "message": report.summary,
            "retryable": False,
        }]

    return update
