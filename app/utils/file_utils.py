
import os
import re
import shutil
import stat
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO


COPY_CHUNK_BYTES = 1024 * 1024

# Archive entries silently dropped (OS metadata).
SKIPPED_ENTRIES = {"__MACOSX", ".DS_Store", "Thumbs.db"}

WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")


class ArchiveError(ValueError):
    """The archive is invalid or unsafe to extract."""


@dataclass
class ExtractionSummary:
    file_count: int
    total_bytes: int
    project_root: Path


@dataclass
class ExtractionLimits:
    max_bytes: int
    max_files: int
    max_compression_ratio: int


def detect_archive_type(path: Path) -> str | None:

    if zipfile.is_zipfile(path):
        return "zip"

    try:
        if tarfile.is_tarfile(path):
            return "tar"
    except OSError:
        return None

    return None


def safe_member_path(name: str) -> PurePosixPath | None:
    """
    Validate an archive member name.

    Returns None for entries to skip; raises ArchiveError for names
    that would escape the destination.
    """

    normalized = name.replace("\\", "/")

    if normalized.startswith("/") or WINDOWS_DRIVE.match(normalized):
        raise ArchiveError(f"Absolute path in archive: {name!r}")

    path = PurePosixPath(normalized)
    parts = [part for part in path.parts if part not in ("", ".")]

    if ".." in parts:
        raise ArchiveError(f"Path traversal in archive: {name!r}")

    if "\x00" in normalized:
        raise ArchiveError("Invalid archive member name")

    if not parts or any(part in SKIPPED_ENTRIES for part in parts):
        return None

    return PurePosixPath(*parts)


class _Budget:

    def __init__(self, limits: ExtractionLimits):
        self.limits = limits
        self.files = 0
        self.bytes = 0

    def add_file(self) -> None:
        self.files += 1
        if self.files > self.limits.max_files:
            raise ArchiveError(f"Archive contains more than {self.limits.max_files} files")

    def add_bytes(self, count: int) -> None:
        self.bytes += count
        if self.bytes > self.limits.max_bytes:
            raise ArchiveError(
                f"Extracted size exceeds {self.limits.max_bytes // (1024 * 1024)} MB"
            )


def _write_member(
    source: BinaryIO,
    destination: Path,
    relative: PurePosixPath,
    executable: bool,
    budget: _Budget,
) -> None:

    target = destination.joinpath(*relative.parts)

    # Defence in depth: the resolved target must stay inside.
    if not target.resolve().is_relative_to(destination.resolve()):
        raise ArchiveError(f"Unsafe archive path: {relative}")

    if target.exists() and (target.is_symlink() or target.is_dir()):
        raise ArchiveError(f"Conflicting archive entry: {relative}")

    target.parent.mkdir(parents=True, exist_ok=True)

    with open(target, "wb") as output:
        while chunk := source.read(COPY_CHUNK_BYTES):
            budget.add_bytes(len(chunk))
            output.write(chunk)

    os.chmod(target, 0o755 if executable else 0o644)


def _extract_zip(archive: Path, destination: Path, limits: ExtractionLimits, budget: _Budget):

    with zipfile.ZipFile(archive) as bundle:

        members = bundle.infolist()

        declared = sum(member.file_size for member in members)
        compressed = sum(member.compress_size for member in members) or 1

        if declared > limits.max_bytes:
            raise ArchiveError("Archive declares more data than the extraction limit")

        if declared > COPY_CHUNK_BYTES and declared / compressed > limits.max_compression_ratio:
            raise ArchiveError("Archive compression ratio is suspiciously high")

        for member in members:

            relative = safe_member_path(member.filename)

            if relative is None or member.is_dir():
                continue

            mode = member.external_attr >> 16

            if stat.S_ISLNK(mode):
                raise ArchiveError(f"Symbolic links are not allowed: {member.filename!r}")

            # Many tools store permission bits without a file type.
            file_type = stat.S_IFMT(mode)

            if file_type and file_type != stat.S_IFREG:
                raise ArchiveError(f"Special files are not allowed: {member.filename!r}")

            budget.add_file()

            with bundle.open(member) as source:
                _write_member(source, destination, relative, bool(mode & 0o111), budget)


def _extract_tar(archive: Path, destination: Path, limits: ExtractionLimits, budget: _Budget):

    archive_size = max(archive.stat().st_size, 1)

    with tarfile.open(archive, mode="r:*") as bundle:

        for member in bundle:

            relative = safe_member_path(member.name)

            if member.issym() or member.islnk():
                raise ArchiveError(f"Links are not allowed: {member.name!r}")

            if member.isdir() or relative is None:
                continue

            if not member.isfile():
                raise ArchiveError(f"Special files are not allowed: {member.name!r}")

            budget.add_file()

            source = bundle.extractfile(member)

            if source is None:
                continue

            with source:
                _write_member(source, destination, relative, bool(member.mode & 0o111), budget)

            if (
                budget.bytes > COPY_CHUNK_BYTES
                and budget.bytes / archive_size > limits.max_compression_ratio
            ):
                raise ArchiveError("Archive compression ratio is suspiciously high")


def find_project_root(directory: Path) -> Path:
    """Use a single top-level folder as the root (common for zips)."""

    entries = [entry for entry in directory.iterdir() if entry.name not in SKIPPED_ENTRIES]

    if len(entries) == 1 and entries[0].is_dir() and not entries[0].is_symlink():
        return entries[0]

    return directory


def safe_extract_archive(
    archive: Path,
    destination: Path,
    limits: ExtractionLimits,
) -> ExtractionSummary:
    """
    Extract a .zip or .tar(.gz/.bz2/.xz) archive safely.

    Rejects absolute paths, path traversal, links, device files, zip
    bombs (size, file count and compression ratio limits) and enforces
    limits on actually written bytes, not only declared sizes.
    On failure the destination is removed.
    """

    archive_type = detect_archive_type(archive)

    if archive_type is None:
        raise ArchiveError("Unsupported archive format; upload a .zip or .tar.gz file")

    destination.mkdir(parents=True, exist_ok=False)
    budget = _Budget(limits)

    try:
        if archive_type == "zip":
            _extract_zip(archive, destination, limits, budget)
        else:
            _extract_tar(archive, destination, limits, budget)

    except (zipfile.BadZipFile, tarfile.TarError, EOFError, OSError) as error:
        shutil.rmtree(destination, ignore_errors=True)
        raise ArchiveError(f"Corrupt archive: {error}") from error

    except ArchiveError:
        shutil.rmtree(destination, ignore_errors=True)
        raise

    if budget.files == 0:
        shutil.rmtree(destination, ignore_errors=True)
        raise ArchiveError("Archive contains no files")

    return ExtractionSummary(
        file_count=budget.files,
        total_bytes=budget.bytes,
        project_root=find_project_root(destination),
    )
