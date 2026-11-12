
from pydantic import BaseModel, Field


class BuildStrategy(BaseModel):
    """
    How the Docker image is constructed. Produced by the strategy
    planner, rendered into a Dockerfile by the generator.

    All paths are relative to build_context (the application root).
    """

    strategy_name: str
    runtime: str
    runtime_version: str
    build_context: str = "."

    multi_stage: bool = False
    builder_image: str | None = None
    runtime_image: str

    working_dir: str = "/app"

    system_packages: list[str] = Field(default_factory=list)

    dependency_files: list[str] = Field(default_factory=list)
    copy_source_before_install: bool = False
    install_command: str | None = None
    production_install_command: str | None = None
    prepare_command: str | None = Field(
        default=None,
        description="Runs before installation, e.g. corepack enable.",
    )
    build_command: str | None = None
    build_output: str | None = None
    prune_command: str | None = None

    user: str = "app"
    create_user: bool = True
    user_id: int = 10001

    env: dict[str, str] = Field(
        default_factory=dict,
        description="Non-secret environment defaults baked into the image.",
    )
    runtime_env_required: list[str] = Field(
        default_factory=list,
        description="Variables that must be supplied with docker run -e.",
    )

    expose_port: int | None = None
    start_command: list[str] = Field(default_factory=list)
    use_shell: bool = False

    dockerignore: list[str] = Field(default_factory=list)

    notes: list[str] = Field(default_factory=list)
