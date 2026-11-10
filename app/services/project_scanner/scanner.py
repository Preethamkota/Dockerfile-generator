
import os
from pathlib import Path


IGNORED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".next",
    "coverage",
    "target",
}


def scan_project(project_root: str | Path) -> list[str]:
    """
    Discover project files and return their relative paths.
    """

    root = Path(project_root).resolve()

    if not root.exists():
        raise FileNotFoundError(
            f"Project directory does not exist: {root}"
        )

    if not root.is_dir():
        raise NotADirectoryError(
            f"Expected a directory, received: {root}"
        )

    discovered_files = []

    for current_dir, directories, files in os.walk(
        root,
        topdown=True,
        followlinks=False
    ):
        # Remove ignored directories before traversing them.
        directories[:] = sorted(
            directory
            for directory in directories
            if directory not in IGNORED_DIRECTORIES
            and not (Path(current_dir) / directory).is_symlink()
        )

        for filename in files:
            file_path = Path(current_dir) / filename

            # Ignore symbolic links.
            if file_path.is_symlink():
                continue

            relative_path = file_path.relative_to(root)

            discovered_files.append(
                relative_path.as_posix()
            )

    return sorted(discovered_files)
