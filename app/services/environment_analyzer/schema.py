
from typing import Any, Literal

from pydantic import BaseModel, Field


# Where a resolved value came from, in decreasing order of trust.
ValueSource = Literal[
    "configuration",     # manifest / config file (package.json, pom.xml)
    "source_code",       # deterministic pattern in application code
    "static_analysis",   # static analyzer inference
    "llm",               # LLM analysis
    "default",           # documented default
]

Confidence = Literal["high", "medium", "low"]

SOURCE_CONFIDENCE: dict[str, Confidence] = {
    "configuration": "high",
    "source_code": "high",
    "static_analysis": "medium",
    "llm": "medium",
    "default": "low",
}


class ResolvedValue(BaseModel):
    """A value together with its provenance."""

    value: Any = None
    source: ValueSource = "default"
    confidence: Confidence = "low"
    evidence: str | None = None

    @property
    def is_known(self) -> bool:
        return self.value is not None


def resolved(
    value: Any,
    source: ValueSource,
    evidence: str | None = None,
    confidence: Confidence | None = None,
) -> ResolvedValue:

    return ResolvedValue(
        value=value,
        source=source,
        confidence=confidence or SOURCE_CONFIDENCE[source],
        evidence=evidence,
    )


def unknown() -> ResolvedValue:
    return ResolvedValue()


class EnvironmentVariableSpec(BaseModel):
    """An environment variable required by the application. No values."""

    name: str
    required: bool = False
    has_default: bool = False
    is_secret: bool = False
    purpose: str | None = None
    sources: list[ValueSource] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)


class ExternalServiceSpec(BaseModel):
    name: str
    service_type: str = "other"
    required: bool = True
    sources: list[ValueSource] = Field(default_factory=list)
    evidence: str | None = None


ApplicationKind = Literal[
    "server",        # long-running network service
    "static_site",   # built frontend served by a web server
    "worker",        # long-running process without inbound port
    "cli",           # runs a command and exits
    "unknown",
]


class RuntimeConfig(BaseModel):
    """
    How the application is built and executed.

    Paths are relative to the project root. app_root is the directory
    containing the primary application (for monorepos).
    """

    language: ResolvedValue = Field(default_factory=unknown)
    framework: ResolvedValue = Field(default_factory=unknown)
    application_kind: ApplicationKind = "unknown"

    runtime: ResolvedValue = Field(default_factory=unknown)
    runtime_version: ResolvedValue = Field(default_factory=unknown)

    app_root: str = "."
    package_manager: ResolvedValue = Field(default_factory=unknown)
    dependency_files: list[str] = Field(
        default_factory=list,
        description="Files copied before installing dependencies.",
    )
    install_requires_source: bool = Field(
        default=False,
        description="Dependency installation needs the full source tree.",
    )
    install_command: ResolvedValue = Field(default_factory=unknown)
    build_command: ResolvedValue = Field(default_factory=unknown)
    build_output: ResolvedValue = Field(default_factory=unknown)

    entrypoint: ResolvedValue = Field(default_factory=unknown)
    start_command: ResolvedValue = Field(default_factory=unknown)
    working_directory: str = "/app"
    port: ResolvedValue = Field(default_factory=unknown)

    environment_variables: list[EnvironmentVariableSpec] = Field(
        default_factory=list
    )
    external_services: list[ExternalServiceSpec] = Field(
        default_factory=list
    )
    system_packages: list[str] = Field(default_factory=list)
    suggested_system_packages: list[str] = Field(
        default_factory=list,
        description="Unverified LLM suggestions; offered to the repair step only.",
    )

    has_wrapper_script: bool = False
    other_components: list[str] = Field(
        default_factory=list,
        description=(
            "Other application roots found in the project (monorepos). "
            "Only app_root is containerized."
        ),
    )
    notes: list[str] = Field(default_factory=list)
