
import logging
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import BinaryIO

from app.core.config import Settings
from app.infrastructure.project_repository import ProjectRecord, ProjectRepository
from app.utils.file_utils import (
    ArchiveError,
    ExtractionLimits,
    safe_extract_archive,
)


logger = logging.getLogger(__name__)

CHUNK_BYTES = 1024 * 1024
NAME_PATTERN = re.compile(r"[^A-Za-z0-9._-]+")
ARCHIVE_SUFFIXES = (".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".zip", ".tar")


class UploadTooLargeError(Exception):
    pass


def project_name(name: str | None, filename: str | None) -> str:
    """Derive a safe display name."""

    candidate = (name or "").strip()

    if not candidate and filename:
        candidate = Path(filename).name
        for suffix in ARCHIVE_SUFFIXES:
            if candidate.lower().endswith(suffix):
                candidate = candidate[: -len(suffix)]
                break

    candidate = NAME_PATTERN.sub("-", candidate).strip("-.")[:100]

    return candidate or "project"


class UploadService:
    """Stores uploaded archives as isolated project directories."""

    def __init__(self, settings: Settings, repository: ProjectRepository):
        self.settings = settings
        self.repository = repository
        self.projects_dir = Path(settings.STORAGE_DIR).resolve() / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    def _save_stream(self, stream: BinaryIO, target: Path) -> int:

        limit = self.settings.MAX_UPLOAD_MB * 1024 * 1024
        total = 0

        with open(target, "wb") as output:
            while chunk := stream.read(CHUNK_BYTES):
                total += len(chunk)
                if total > limit:
                    raise UploadTooLargeError(
                        f"Upload exceeds {self.settings.MAX_UPLOAD_MB} MB"
                    )
                output.write(chunk)

        return total

    def create_project(
        self,
        stream: BinaryIO,
        filename: str | None,
        name: str | None = None,
    ) -> ProjectRecord:
        """
        Save and extract an uploaded archive into
        STORAGE_DIR/projects/<project_id>/source.
        """

        project_id = uuid.uuid4().hex
        project_dir = self.projects_dir / project_id

        with tempfile.TemporaryDirectory(prefix="dfgen-upload-") as temp_dir:

            archive = Path(temp_dir) / "upload"
            size = self._save_stream(stream, archive)

            try:
                summary = safe_extract_archive(
                    archive,
                    project_dir / "source",
                    ExtractionLimits(
                        max_bytes=self.settings.MAX_EXTRACTED_MB * 1024 * 1024,
                        max_files=self.settings.MAX_ARCHIVE_FILES,
                        max_compression_ratio=self.settings.MAX_COMPRESSION_RATIO,
                    ),
                )
            except ArchiveError:
                shutil.rmtree(project_dir, ignore_errors=True)
                raise

        record = ProjectRecord(
            project_id=project_id,
            name=project_name(name, filename),
            source_path=str(summary.project_root),
            upload_info={
                "filename": Path(filename).name if filename else None,
                "archive_bytes": size,
                "file_count": summary.file_count,
                "extracted_bytes": summary.total_bytes,
            },
        )

        try:
            self.repository.create(record)
        except Exception:
            shutil.rmtree(project_dir, ignore_errors=True)
            raise

        logger.info(
            "Project %s uploaded: %d files, %d bytes",
            project_id, summary.file_count, summary.total_bytes,
        )

        return record
