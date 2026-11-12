
from typing import Annotated

from fastapi import APIRouter, File, Form, Path, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from app.models.schemas import (
    AnalysisStartedResponse,
    ErrorResponse,
    ProjectHistoryResponse,
    ProjectListResponse,
    ProjectResultResponse,
    ProjectSummary,
    ProjectStatusResponse,
    ProjectUploadResponse,
)
from app.services.pipeline_runner import PipelineConflictError, PipelineRunner
from app.services.upload_service import UploadService


router = APIRouter(prefix="/projects", tags=["projects"])

ProjectId = Annotated[
    str,
    Path(pattern=r"^[0-9a-f]{32}$", description="Project identifier"),
]

ERRORS = {
    404: {"model": ErrorResponse, "description": "Project not found"},
    409: {"model": ErrorResponse, "description": "Conflicting project state"},
}


def _runner(request: Request) -> PipelineRunner:
    return request.app.state.runner


def _uploads(request: Request) -> UploadService:
    return request.app.state.uploads


@router.get("", response_model=ProjectListResponse)
async def list_projects(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Most recently uploaded projects."""

    records = await run_in_threadpool(_runner(request).list_projects, limit)

    return ProjectListResponse(projects=[
        ProjectSummary(
            project_id=record.project_id,
            name=record.name,
            status=record.status,
            file_count=record.upload_info.get("file_count"),
            error=record.error,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
        for record in records
    ])


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    response_model=ProjectUploadResponse,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid or unsafe archive"},
        413: {"model": ErrorResponse, "description": "Upload too large"},
    },
)
async def upload_project(
    request: Request,
    file: Annotated[UploadFile, File(description=".zip or .tar.gz project archive")],
    name: Annotated[str | None, Form(max_length=100)] = None,
):
    """Upload a project archive. Extraction is validated for safety."""

    record = await run_in_threadpool(
        _uploads(request).create_project, file.file, file.filename, name
    )

    return ProjectUploadResponse(
        project_id=record.project_id,
        name=record.name,
        status=record.status,
        file_count=record.upload_info["file_count"],
        extracted_bytes=record.upload_info["extracted_bytes"],
        created_at=record.created_at,
    )


@router.post(
    "/{project_id}/analyze",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AnalysisStartedResponse,
    responses=ERRORS,
)
async def analyze_project(request: Request, project_id: ProjectId):
    """Start a new analysis and build execution in the background."""

    record = await run_in_threadpool(_runner(request).start, project_id)

    return AnalysisStartedResponse(
        project_id=project_id,
        thread_id=record.current_thread_id,
        status=record.status,
    )


@router.post(
    "/{project_id}/resume",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AnalysisStartedResponse,
    responses=ERRORS,
)
async def resume_project(request: Request, project_id: ProjectId):
    """Resume an interrupted execution from its last checkpoint."""

    record = await run_in_threadpool(_runner(request).resume, project_id)

    return AnalysisStartedResponse(
        project_id=project_id,
        thread_id=record.current_thread_id,
        status=record.status,
    )


@router.get(
    "/{project_id}/status",
    response_model=ProjectStatusResponse,
    responses=ERRORS,
)
async def project_status(request: Request, project_id: ProjectId):

    data = await run_in_threadpool(_runner(request).status, project_id)

    return ProjectStatusResponse(
        **data,
        max_attempts=request.app.state.settings.MAX_BUILD_ATTEMPTS,
    )


@router.get(
    "/{project_id}/result",
    response_model=ProjectResultResponse,
    responses=ERRORS,
)
async def project_result(request: Request, project_id: ProjectId):
    """Final Dockerfile and build outcome. 409 while still running."""

    runner = _runner(request)
    result = await run_in_threadpool(runner.result, project_id)

    if result is None:
        current = await run_in_threadpool(runner.status, project_id)
        raise PipelineConflictError(
            f"No result yet; project status is '{current['status']}'"
        )

    return ProjectResultResponse(project_id=project_id, **result)


@router.get(
    "/{project_id}/history",
    response_model=ProjectHistoryResponse,
    responses=ERRORS,
)
async def project_history(request: Request, project_id: ProjectId):
    """Build attempts and checkpoints of the current execution."""

    data = await run_in_threadpool(_runner(request).history, project_id)

    for checkpoint in data["checkpoints"]:
        created = checkpoint.get("created_at")
        checkpoint["created_at"] = str(created) if created is not None else None

    return ProjectHistoryResponse(**data)
