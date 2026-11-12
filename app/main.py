
import logging
import time
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes.project import router as project_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.infrastructure.persistence import PersistenceError, open_persistence
from app.infrastructure.project_repository import (
    InMemoryProjectRepository,
    PostgresProjectRepository,
    ProjectNotFoundError,
)
from app.models.schemas import HealthResponse
from app.services.docker_validator import DockerExecutor
from app.services.pipeline_runner import PipelineConflictError, PipelineRunner
from app.services.upload_service import UploadService, UploadTooLargeError
from app.utils.file_utils import ArchiveError
from app.workflows import PipelineDependencies, compile_pipeline


logger = logging.getLogger(__name__)

# Allowance for multipart framing on top of the file itself.
MULTIPART_OVERHEAD_BYTES = 64 * 1024

# Production build of the React frontend (npm run build in frontend/).
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def create_app(
    settings: Settings | None = None,
    dependencies: PipelineDependencies | None = None,
    frontend_dist: Path | None = FRONTEND_DIST,
) -> FastAPI:
    """
    Build the FastAPI application.

    dependencies allows tests to inject a fake LLM and Docker executor.
    """

    settings = settings or get_settings()
    configure_logging(settings.LOG_LEVEL)

    @asynccontextmanager
    async def lifespan(app: FastAPI):

        with ExitStack() as stack:
            persistence = stack.enter_context(open_persistence(settings))

            if persistence.pool is not None:
                repository = PostgresProjectRepository(persistence.pool)
                repository.setup()
            else:
                repository = InMemoryProjectRepository()

            pipeline_dependencies = dependencies or PipelineDependencies(settings=settings)
            graph = compile_pipeline(pipeline_dependencies, persistence.checkpointer)

            runner = PipelineRunner(graph, repository, settings.PIPELINE_WORKERS)
            stack.callback(runner.shutdown)

            recovered = runner.recover_interrupted(settings.AUTO_RESUME_INTERRUPTED)
            if recovered:
                logger.warning("Marked %d interrupted execution(s)", len(recovered))

            app.state.settings = settings
            app.state.persistence = persistence
            app.state.runner = runner
            app.state.uploads = UploadService(settings, repository)
            app.state.docker = pipeline_dependencies.docker or DockerExecutor(settings)

            yield

    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="AI-powered Dockerfile generation system",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_logging(request: Request, call_next):

        content_length = request.headers.get("content-length")
        limit = settings.MAX_UPLOAD_MB * 1024 * 1024 + MULTIPART_OVERHEAD_BYTES

        if content_length and content_length.isdigit() and int(content_length) > limit:
            return JSONResponse(
                status_code=413,
                content={"detail": f"Upload exceeds {settings.MAX_UPLOAD_MB} MB"},
            )

        started = time.monotonic()
        response = await call_next(request)

        logger.info(
            "%s %s -> %d (%.0f ms)",
            request.method, request.url.path, response.status_code,
            (time.monotonic() - started) * 1000,
        )

        return response

    def error(status_code: int, detail: str) -> JSONResponse:
        return JSONResponse(status_code=status_code, content={"detail": detail})

    @app.exception_handler(ProjectNotFoundError)
    async def not_found(_: Request, exc: ProjectNotFoundError):
        return error(404, "Project not found")

    @app.exception_handler(PipelineConflictError)
    async def conflict(_: Request, exc: PipelineConflictError):
        return error(409, str(exc))

    @app.exception_handler(ArchiveError)
    async def bad_archive(_: Request, exc: ArchiveError):
        return error(400, str(exc))

    @app.exception_handler(UploadTooLargeError)
    async def too_large(_: Request, exc: UploadTooLargeError):
        return error(413, str(exc))

    @app.exception_handler(PersistenceError)
    async def database_unavailable(_: Request, exc: PersistenceError):
        logger.error("Persistence error: %s", exc)
        return error(503, "Database unavailable")

    @app.get("/health", response_model=HealthResponse, tags=["health"])
    async def health(request: Request):
        docker_ok = await run_in_threadpool(request.app.state.docker.is_available)
        return HealthResponse(
            status="ok",
            persistence=request.app.state.persistence.backend,
            docker_available=docker_ok,
        )

    app.include_router(project_router, prefix=settings.API_V1_PREFIX)

    # Mounted last so API, /docs and /health take precedence.
    if frontend_dist is not None and (frontend_dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
    else:
        logger.info("Frontend build not found; serving the API only")

    return app


app = create_app()
