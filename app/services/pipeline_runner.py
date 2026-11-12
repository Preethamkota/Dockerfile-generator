
import logging
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from app.infrastructure.project_repository import (
    ProjectNotFoundError,
    ProjectRecord,
    ProjectRepository,
)
from app.workflows.graph import initial_state, run_config


logger = logging.getLogger(__name__)


class PipelineConflictError(Exception):
    """The requested action conflicts with the project's current state."""


class PipelineRunner:
    """
    Runs graph executions in background worker threads.

    Every execution gets a new thread_id; the compiled graph's
    checkpointer persists state after each node, so an execution that
    stops unexpectedly can be resumed from its last checkpoint.
    """

    def __init__(self, graph, repository: ProjectRepository, max_workers: int = 2):
        self.graph = graph
        self.repository = repository
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="dfgen-pipeline"
        )
        self._active: dict[str, Future] = {}
        self._lock = threading.Lock()

    # --------------------------------------------------------------
    # Lifecycle
    # --------------------------------------------------------------

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    def recover_interrupted(self, auto_resume: bool = False) -> list[str]:
        """
        Mark executions left "running" by a previous process as
        interrupted and optionally resume them.
        """

        recovered = []

        for record in self.repository.list_by_status("running"):
            if self.is_active(record.project_id):
                continue

            self.repository.update(
                record.project_id,
                status="interrupted",
                error="Execution stopped before completion (process restart)",
            )
            recovered.append(record.project_id)

        if auto_resume:
            for project_id in recovered:
                try:
                    self.resume(project_id)
                except PipelineConflictError as error:
                    logger.warning("Could not resume %s: %s", project_id, error)

        return recovered

    def is_active(self, project_id: str) -> bool:
        with self._lock:
            future = self._active.get(project_id)
            return future is not None and not future.done()

    def wait(self, project_id: str, timeout: float | None = None) -> None:
        """Block until the active execution finishes (tests, CLI)."""

        with self._lock:
            future = self._active.get(project_id)

        if future is not None:
            future.result(timeout=timeout)

    # --------------------------------------------------------------
    # Commands
    # --------------------------------------------------------------

    def _get(self, project_id: str) -> ProjectRecord:
        record = self.repository.get(project_id)

        if record is None:
            raise ProjectNotFoundError(project_id)

        return record

    def _submit(self, project_id: str, thread_id: str, graph_input: dict | None) -> None:

        with self._lock:
            current = self._active.get(project_id)

            if current is not None and not current.done():
                raise PipelineConflictError("An execution is already running for this project")

            self._active[project_id] = self._executor.submit(
                self._execute, project_id, thread_id, graph_input
            )

    def start(self, project_id: str) -> ProjectRecord:
        """Start a new execution with a new thread_id."""

        record = self._get(project_id)

        if record.status == "running" or self.is_active(project_id):
            raise PipelineConflictError("Project analysis is already running")

        thread_id = uuid.uuid4().hex

        record = self.repository.update(
            project_id,
            status="running",
            current_thread_id=thread_id,
            thread_ids=record.thread_ids + [thread_id],
            error=None,
        )

        self._submit(
            project_id,
            thread_id,
            initial_state(project_id, record.source_path, record.name),
        )

        return record

    def resume(self, project_id: str) -> ProjectRecord:
        """Continue the current execution from its last checkpoint."""

        record = self._get(project_id)

        if record.current_thread_id is None:
            raise PipelineConflictError("Project has never been analyzed")

        if self.is_active(project_id):
            raise PipelineConflictError("Project analysis is already running")

        snapshot = self.graph.get_state(run_config(record.current_thread_id))

        if not snapshot.next:
            raise PipelineConflictError("The last execution already finished; start a new analysis")

        record = self.repository.update(project_id, status="running", error=None)
        self._submit(project_id, record.current_thread_id, None)

        return record

    def _execute(self, project_id: str, thread_id: str, graph_input: dict | None) -> None:

        config = run_config(thread_id)

        try:
            values = self.graph.invoke(graph_input, config)

        except Exception as error:  # noqa: BLE001 - recorded, execution is resumable
            logger.exception("Execution %s for project %s interrupted", thread_id, project_id)
            self.repository.update(
                project_id,
                status="interrupted",
                error=f"{type(error).__name__}: {error}",
            )
            return

        status = "completed" if values.get("status") == "completed" else "failed"
        reason = (values.get("final_result") or {}).get("reason")

        self.repository.update(project_id, status=status, error=reason)

        logger.info("Execution %s for project %s %s", thread_id, project_id, status)

    # --------------------------------------------------------------
    # Queries
    # --------------------------------------------------------------

    def _snapshot(self, record: ProjectRecord):
        if record.current_thread_id is None:
            return None
        return self.graph.get_state(run_config(record.current_thread_id))

    def list_projects(self, limit: int = 20) -> list[ProjectRecord]:
        return self.repository.list_recent(limit)

    def status(self, project_id: str) -> dict[str, Any]:

        record = self._get(project_id)
        snapshot = self._snapshot(record)
        values = snapshot.values if snapshot else {}

        return {
            "project_id": project_id,
            "name": record.name,
            "status": record.status,
            "thread_id": record.current_thread_id,
            "current_stage": values.get("current_stage"),
            "next_stages": list(snapshot.next) if snapshot else [],
            "attempts_used": len(values.get("attempts") or []),
            "errors": values.get("errors") or [],
            "error": record.error,
            "updated_at": record.updated_at,
        }

    def result(self, project_id: str) -> dict[str, Any] | None:

        record = self._get(project_id)
        snapshot = self._snapshot(record)

        if snapshot is None:
            return None

        return snapshot.values.get("final_result")

    def history(self, project_id: str, max_checkpoints: int = 100) -> dict[str, Any]:

        record = self._get(project_id)
        snapshot = self._snapshot(record)
        attempts = (snapshot.values.get("attempts") if snapshot else None) or []

        checkpoints = []

        if record.current_thread_id:
            for item in self.graph.get_state_history(
                run_config(record.current_thread_id), limit=max_checkpoints
            ):
                checkpoints.append({
                    "checkpoint_id": item.config["configurable"].get("checkpoint_id"),
                    "created_at": item.created_at,
                    "step": (item.metadata or {}).get("step"),
                    "stage": item.values.get("current_stage"),
                    "next_stages": list(item.next),
                })

        return {
            "project_id": project_id,
            "thread_ids": record.thread_ids,
            "current_thread_id": record.current_thread_id,
            "attempts": attempts,
            "checkpoints": checkpoints,
        }
