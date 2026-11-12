
from pydantic import BaseModel, Field, field_validator

from app.services.dockerfile_generator.linter import lint_errors


class GeneratedDockerfile(BaseModel):
    """LLM output for a Dockerfile repair. Validated by the linter."""

    diagnosis: str = Field(
        description="Root cause of the previous build failure, in one or two sentences."
    )
    changes: list[str] = Field(
        default_factory=list,
        description="Each change made to the Dockerfile and why.",
    )
    dockerfile: str = Field(
        description="The complete corrected Dockerfile."
    )
    dockerignore: str | None = Field(
        default=None,
        description="Complete .dockerignore content, or null to keep the current one.",
    )

    @field_validator("dockerfile")
    @classmethod
    def validate_dockerfile(cls, dockerfile: str) -> str:

        dockerfile = dockerfile.strip()

        # Models sometimes wrap the file in a markdown fence.
        if dockerfile.startswith("```"):
            dockerfile = dockerfile.split("\n", 1)[1] if "\n" in dockerfile else ""
            dockerfile = dockerfile.rsplit("```", 1)[0].strip()

        errors = lint_errors(dockerfile)

        if errors:
            raise ValueError(
                "Dockerfile violates required rules: " + "; ".join(errors)
            )

        return dockerfile + "\n"

    @field_validator("changes", mode="before")
    @classmethod
    def none_as_empty(cls, value):
        return [] if value is None else value
