
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    detail: str


class ProjectUploadResponse(BaseModel):
    project_id: str
    name: str
    status: str
    file_count: int
    extracted_bytes: int
    created_at: datetime


class ProjectSummary(BaseModel):
    project_id: str
    name: str
    status: str
    file_count: int | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    projects: list[ProjectSummary]


class AnalysisStartedResponse(BaseModel):
    project_id: str
    thread_id: str
    status: str


class StageError(BaseModel):
    stage: str | None = None
    error_type: str | None = None
    message: str | None = None
    retryable: bool | None = None


class ProjectStatusResponse(BaseModel):
    project_id: str
    name: str
    status: str
    thread_id: str | None
    current_stage: str | None
    next_stages: list[str]
    attempts_used: int
    max_attempts: int
    errors: list[StageError]
    error: str | None
    updated_at: datetime


class EnvironmentVariableInfo(BaseModel):
    name: str
    required: bool
    is_secret: bool


class ProjectResultResponse(BaseModel):
    project_id: str
    status: str = Field(description="success or failed")
    dockerfile: str | None = None
    dockerignore: str | None = None
    build_context: str | None = None
    attempts_used: int = 0
    summary: dict[str, Any] | None = None
    environment_variables: list[EnvironmentVariableInfo] = Field(default_factory=list)
    runtime_requirements: list[str] = Field(default_factory=list)
    other_components: list[str] = Field(default_factory=list)
    image_validation: dict[str, Any] | None = None
    smoke_test: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    run_instructions: str | None = None
    # Failure fields
    failed_stage: str | None = None
    reason: str | None = None
    last_dockerfile: str | None = None
    last_error: dict[str, Any] | None = None
    errors: list[StageError] = Field(default_factory=list)


class AttemptRecord(BaseModel):
    attempt_number: int
    status: str
    generated_by: str | None = None
    dockerfile: str | None = None
    duration_seconds: float | None = None
    exit_code: int | None = None
    timed_out: bool = False
    error_analysis: dict[str, Any] | None = None
    correction: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)
    logs_tail: str = ""
    started_at: str | None = None
    finished_at: str | None = None


class CheckpointInfo(BaseModel):
    checkpoint_id: str | None
    created_at: str | None
    step: int | None
    stage: str | None
    next_stages: list[str]


class ProjectHistoryResponse(BaseModel):
    project_id: str
    thread_ids: list[str]
    current_thread_id: str | None
    attempts: list[AttemptRecord]
    checkpoints: list[CheckpointInfo]


class HealthResponse(BaseModel):
    status: str
    persistence: str
    docker_available: bool
