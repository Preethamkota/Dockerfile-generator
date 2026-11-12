
import os
import shutil
import stat
import tempfile
from pathlib import Path

from app.utils.redaction import is_sensitive_file


# Never copied into a build context.
EXCLUDED_DIRECTORIES = {
    ".git", ".hg", ".svn",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
    "node_modules", ".venv", "venv",
    ".idea", ".vscode",
}


class BuildContextError(Exception):
    """The build context could not be created safely."""


def _is_virtualenv(directory: Path) -> bool:
    return (directory / "pyvenv.cfg").is_file()


def prepare_build_context(
    project_root: str | Path,
    build_context: str,
    dockerfile: str,
    dockerignore: str,
    max_bytes: int,
    max_files: int,
) -> Path:
    """
    Copy the application into an isolated temporary directory.

    Symlinks, special files, sensitive files (.env, keys, credentials),
    VCS metadata and dependency/virtualenv directories are not copied.
    The generated Dockerfile and .dockerignore are written into it.

    The caller must delete the returned directory.
    """

    try:
        root = Path(project_root).resolve(strict=True)
        source = (root / build_context).resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise BuildContextError(f"Project directory unavailable: {error}") from error

    if not source.is_relative_to(root) or not source.is_dir():
        raise BuildContextError(f"Invalid build context: {build_context}")

    destination = Path(tempfile.mkdtemp(prefix="dfgen-build-"))
    total_bytes = 0
    total_files = 0

    try:
        for current, directories, files in os.walk(source, followlinks=False):

            current_path = Path(current)

            directories[:] = [
                name for name in directories
                if name not in EXCLUDED_DIRECTORIES
                and not (current_path / name).is_symlink()
                and not _is_virtualenv(current_path / name)
            ]

            for name in files:

                path = current_path / name
                relative = path.relative_to(source)

                if is_sensitive_file(relative.as_posix()):
                    continue

                info = path.lstat()

                # Regular files only: no symlinks, devices, sockets, FIFOs
                if not stat.S_ISREG(info.st_mode):
                    continue

                total_files += 1
                total_bytes += info.st_size

                if total_files > max_files:
                    raise BuildContextError(
                        f"Build context exceeds {max_files} files"
                    )

                if total_bytes > max_bytes:
                    raise BuildContextError(
                        f"Build context exceeds {max_bytes // (1024 * 1024)} MB"
                    )

                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target, follow_symlinks=False)
                # Keep execute bits (gradlew, mvnw) but drop setuid/setgid
                os.chmod(target, stat.S_IMODE(info.st_mode) & 0o755)

        (destination / "Dockerfile").write_text(dockerfile, encoding="utf-8")
        (destination / ".dockerignore").write_text(dockerignore, encoding="utf-8")

    except BuildContextError:
        shutil.rmtree(destination, ignore_errors=True)
        raise

    except OSError as error:
        shutil.rmtree(destination, ignore_errors=True)
        raise BuildContextError(f"Failed to copy project files: {error}") from error

    return destination
