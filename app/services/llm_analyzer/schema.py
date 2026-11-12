
import re
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    field_validator,
)


# Where a finding came from. "source_code" and "configuration" are
# facts read from project files; "static_analysis" comes from the
# deterministic analyzers; "inferred" is an assumption by the model.
EvidenceSource = Literal[
    "source_code",
    "configuration",
    "static_analysis",
    "inferred",
    "unknown",
]

ServiceType = Literal[
    "database",
    "cache",
    "message_broker",
    "object_storage",
    "search",
    "external_api",
    "other",
]

ENV_VAR_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _none_as_empty_list(value):
    # LLMs frequently return null for empty collections.
    return [] if value is None else value


def _none_as_unknown(value):
    return "unknown" if value is None else value


StrList = Annotated[
    list[str],
    BeforeValidator(_none_as_empty_list),
]

Source = Annotated[
    EvidenceSource,
    BeforeValidator(_none_as_unknown),
]


def _clean_strings(values: list[str]) -> list[str]:
    """Strip whitespace, drop empty values and remove duplicates."""

    cleaned = []

    for value in values:
        value = value.strip()

        if value and value not in cleaned:
            cleaned.append(value)

    return cleaned


class RuntimeInfo(BaseModel):
    language: str = Field(
        description="Primary programming language, e.g. Python."
    )
    runtime: str | None = Field(
        default=None,
        description="Runtime environment, e.g. CPython, Node.js, JVM.",
    )
    version: str | None = Field(
        default=None,
        description=(
            "Runtime version only if declared in the project "
            "(e.g. .python-version, engines, requires-python)."
        ),
    )
    version_source: Source = "unknown"


class ExecutionInfo(BaseModel):
    entrypoint: str | None = Field(
        default=None,
        description="Relative path of the application entry file.",
    )
    start_command: str | None = Field(
        default=None,
        description="Command that starts the application in production.",
    )
    start_command_source: Source = "unknown"
    port: int | None = Field(default=None, ge=1, le=65535)
    port_source: Source = "unknown"
    host: str | None = Field(
        default=None,
        description="Bind address used by the application, if known.",
    )
    working_directory: str | None = Field(
        default=None,
        description=(
            "Directory, relative to the project root, from which the "
            "start command must run."
        ),
    )


class Dependencies(BaseModel):
    production: StrList = Field(default_factory=list)
    development: StrList = Field(default_factory=list)
    system_packages: StrList = Field(
        default_factory=list,
        description=(
            "OS-level packages required at build or run time "
            "(e.g. libpq-dev), only when evidenced by the project."
        ),
    )

    @field_validator("production", "development", "system_packages")
    @classmethod
    def clean(cls, values: list[str]) -> list[str]:
        return _clean_strings(values)


class ExternalService(BaseModel):
    name: str
    service_type: ServiceType = "other"
    purpose: str | None = None
    required: bool = True
    evidence: str | None = Field(
        default=None,
        description="File and short snippet proving the dependency.",
    )
    source: Source = "unknown"


class EnvironmentVariable(BaseModel):
    """An environment variable. Values are never recorded."""

    name: str
    purpose: str | None = None
    required: bool | None = None
    has_default: bool | None = None
    is_secret: bool = False
    source: Source = "unknown"

    @field_validator("name")
    @classmethod
    def validate_name(cls, name: str) -> str:
        name = name.strip()

        if not ENV_VAR_PATTERN.match(name):
            raise ValueError(f"Invalid environment variable name: {name!r}")

        return name


def _coerce_environment_variable(value):
    # Backward compatibility: plain variable names are accepted.
    if isinstance(value, str):
        return {"name": value}

    return value


class BuildRequirements(BaseModel):
    build_required: bool = False
    build_command: str | None = None
    build_source: Source = "unknown"
    build_output: str | None = Field(
        default=None,
        description="Build artefact location, e.g. dist/ or target/*.jar.",
    )


class DeploymentRequirements(BaseModel):
    install_dependencies: bool = True
    expose_ports: Annotated[
        list[int],
        BeforeValidator(_none_as_empty_list),
    ] = Field(default_factory=list)
    persistent_storage: bool = False
    storage_paths: StrList = Field(default_factory=list)
    network_requirements: StrList = Field(
        default_factory=list,
        description="Inbound/outbound network needs, e.g. outbound HTTPS.",
    )
    assumptions: StrList = Field(
        default_factory=list,
        description="Deployment assumptions not proven by project files.",
    )

    @field_validator("expose_ports")
    @classmethod
    def validate_ports(cls, ports: list[int]) -> list[int]:
        unique_ports = []

        for port in ports:
            if not 1 <= port <= 65535:
                raise ValueError(f"Invalid port: {port}")

            if port not in unique_ports:
                unique_ports.append(port)

        return unique_ports


class ProjectAnalysis(BaseModel):
    project_name: str | None = None
    project_summary: str = Field(
        description="One or two sentences describing the application."
    )
    project_type: str = Field(
        description="e.g. api, web_application, worker, cli, library."
    )

    runtime: RuntimeInfo
    execution: ExecutionInfo

    dependencies: Dependencies

    external_services: Annotated[
        list[ExternalService],
        BeforeValidator(_none_as_empty_list),
    ] = Field(default_factory=list)

    environment_variables: Annotated[
        list[
            Annotated[
                EnvironmentVariable,
                BeforeValidator(_coerce_environment_variable),
            ]
        ],
        BeforeValidator(_none_as_empty_list),
    ] = Field(default_factory=list)

    build_requirements: BuildRequirements

    deployment_requirements: DeploymentRequirements

    missing_information: StrList = Field(
        default_factory=list,
        description="Information required to run the app that is absent.",
    )

    uncertainties: StrList = Field(default_factory=list)

    @field_validator("environment_variables")
    @classmethod
    def deduplicate_environment_variables(
        cls,
        variables: list[EnvironmentVariable],
    ) -> list[EnvironmentVariable]:

        unique = {}

        for variable in variables:
            unique.setdefault(variable.name, variable)

        return list(unique.values())

    @field_validator("missing_information", "uncertainties")
    @classmethod
    def clean(cls, values: list[str]) -> list[str]:
        return _clean_strings(values)
