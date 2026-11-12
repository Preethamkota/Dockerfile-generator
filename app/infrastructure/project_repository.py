
import threading
from datetime import datetime, timezone
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field


ProjectStatus = Literal[
    "uploaded",      # archive extracted, never analyzed
    "running",       # pipeline executing
    "completed",     # Dockerfile built successfully
    "failed",        # pipeline finished without a Dockerfile
    "interrupted",   # execution stopped unexpectedly; resumable
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ProjectRecord(BaseModel):
    """Permanent application data for an uploaded project."""

    project_id: str
    name: str
    source_path: str
    status: ProjectStatus = "uploaded"
    thread_ids: list[str] = Field(default_factory=list)
    current_thread_id: str | None = None
    error: str | None = None
    upload_info: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ProjectNotFoundError(KeyError):
    pass


class ProjectRepository(Protocol):

    def create(self, record: ProjectRecord) -> ProjectRecord: ...

    def get(self, project_id: str) -> ProjectRecord | None: ...

    def update(self, project_id: str, **fields: Any) -> ProjectRecord: ...

    def list_by_status(self, status: str) -> list[ProjectRecord]: ...

    def list_recent(self, limit: int) -> list[ProjectRecord]: ...


class InMemoryProjectRepository:
    """Thread-safe repository for development and tests."""

    def __init__(self):
        self._records: dict[str, ProjectRecord] = {}
        self._lock = threading.Lock()

    def create(self, record: ProjectRecord) -> ProjectRecord:
        with self._lock:
            self._records[record.project_id] = record.model_copy(deep=True)
        return record

    def get(self, project_id: str) -> ProjectRecord | None:
        with self._lock:
            record = self._records.get(project_id)
            return record.model_copy(deep=True) if record else None

    def update(self, project_id: str, **fields: Any) -> ProjectRecord:
        with self._lock:
            record = self._records.get(project_id)
            if record is None:
                raise ProjectNotFoundError(project_id)
            updated = record.model_copy(update={**fields, "updated_at": utc_now()})
            self._records[project_id] = ProjectRecord.model_validate(updated.model_dump())
            return self._records[project_id].model_copy(deep=True)

    def list_by_status(self, status: str) -> list[ProjectRecord]:
        with self._lock:
            return [
                record.model_copy(deep=True)
                for record in self._records.values()
                if record.status == status
            ]

    def list_recent(self, limit: int) -> list[ProjectRecord]:
        with self._lock:
            records = sorted(
                self._records.values(),
                key=lambda record: record.created_at,
                reverse=True,
            )
            return [record.model_copy(deep=True) for record in records[:limit]]


class PostgresProjectRepository:
    """
    Project records in their own table, separate from LangGraph's
    checkpoint tables.
    """

    COLUMNS = (
        "project_id", "name", "source_path", "status", "thread_ids",
        "current_thread_id", "error", "upload_info", "created_at", "updated_at",
    )

    def __init__(self, pool):
        self.pool = pool

    def setup(self) -> None:
        with self.pool.connection() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS dfgen_projects (
                    project_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    source_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    thread_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
                    current_thread_id TEXT,
                    error TEXT,
                    upload_info JSONB NOT NULL DEFAULT '{}'::jsonb,
                    created_at TIMESTAMPTZ NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL
                )
            """)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS dfgen_projects_status_idx "
                "ON dfgen_projects (status)"
            )

    @staticmethod
    def _params(values: dict[str, Any]) -> dict[str, Any]:
        from psycopg.types.json import Jsonb

        return {
            key: Jsonb(value) if key in ("thread_ids", "upload_info") else value
            for key, value in values.items()
        }

    def create(self, record: ProjectRecord) -> ProjectRecord:
        values = record.model_dump()
        columns = ", ".join(self.COLUMNS)
        placeholders = ", ".join(f"%({column})s" for column in self.COLUMNS)

        with self.pool.connection() as connection:
            connection.execute(
                f"INSERT INTO dfgen_projects ({columns}) VALUES ({placeholders})",
                self._params(values),
            )

        return record

    def get(self, project_id: str) -> ProjectRecord | None:
        with self.pool.connection() as connection:
            row = connection.execute(
                "SELECT * FROM dfgen_projects WHERE project_id = %s",
                (project_id,),
            ).fetchone()

        return ProjectRecord.model_validate(row) if row else None

    def update(self, project_id: str, **fields: Any) -> ProjectRecord:
        unknown = set(fields) - set(self.COLUMNS)

        if unknown:
            raise ValueError(f"Unknown project fields: {sorted(unknown)}")

        fields["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = %({key})s" for key in fields)

        with self.pool.connection() as connection:
            row = connection.execute(
                f"UPDATE dfgen_projects SET {assignments} "
                "WHERE project_id = %(project_id)s RETURNING *",
                self._params({**fields, "project_id": project_id}),
            ).fetchone()

        if row is None:
            raise ProjectNotFoundError(project_id)

        return ProjectRecord.model_validate(row)

    def list_by_status(self, status: str) -> list[ProjectRecord]:
        with self.pool.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM dfgen_projects WHERE status = %s ORDER BY created_at",
                (status,),
            ).fetchall()

        return [ProjectRecord.model_validate(row) for row in rows]

    def list_recent(self, limit: int) -> list[ProjectRecord]:
        with self.pool.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM dfgen_projects ORDER BY created_at DESC LIMIT %s",
                (limit,),
            ).fetchall()

        return [ProjectRecord.model_validate(row) for row in rows]
