
import os
from pathlib import Path


# Directories that should not be traversed
IGNORED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".next",
    ".nuxt",
    ".angular",
    "dist",
    "build",
    "coverage",
    ".idea",
    ".vscode",
}


# Important files regardless of extension
IMPORTANT_FILENAMES = {
    "Dockerfile",
    "Dockerfile.dev",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
    ".dockerignore",
    "requirements.txt",
    "pyproject.toml",
    "Pipfile",
    "Pipfile.lock",
    "poetry.lock",
    "uv.lock",
    "setup.py",
    "setup.cfg",
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lockb",
    "bun.lock",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "gradle.properties",
    "Cargo.toml",
    "Cargo.lock",
    "go.mod",
    "go.sum",
    "Gemfile",
    "Gemfile.lock",
    "composer.json",
    "composer.lock",
    "Makefile",
    "README",
    "README.md",
    "README.txt",
    "Procfile",
    ".nvmrc",
    ".node-version",
    ".python-version",
    "tsconfig.json",
}


# Relevant source-code and configuration extensions
RELEVANT_EXTENSIONS = {
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".java",
    ".kt",
    ".kts",
    ".go",
    ".rs",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".cs",
    ".php",
    ".rb",
    ".swift",
    ".scala",
    ".sh",
    ".bash",
    ".sql",
    ".html",
    ".css",
    ".scss",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".xml",
    ".ini",
    ".cfg",
    ".properties",
    ".md",
    ".txt",
}


def _should_include_file(file_path: Path) -> bool:
    """
    Determine whether a file is relevant for project analysis.

    A file is included if:
    1. Its filename belongs to IMPORTANT_FILENAMES.
    2. Its extension belongs to RELEVANT_EXTENSIONS.
    """

    filename = file_path.name

    if filename in IMPORTANT_FILENAMES:
        return True

    if file_path.suffix.lower() in RELEVANT_EXTENSIONS:
        return True

    return False


def scan_project(project_root: str | Path) -> list[str]:
    """
    Recursively scan a project directory and return
    relevant file paths relative to the project root.

    Args:
        project_root: Root directory of the uploaded project.

    Returns:
        Sorted list of relevant relative file paths.

    Raises:
        FileNotFoundError: If the project directory does not exist.
        NotADirectoryError: If the supplied path is not a directory.
        PermissionError: If the root directory cannot be accessed.
    """

    root = Path(project_root).expanduser()

    if not root.exists():
        raise FileNotFoundError(
            f"Project directory does not exist: {root}"
        )

    if not root.is_dir():
        raise NotADirectoryError(
            f"Provided path is not a directory: {root}"
        )

    root = root.resolve()

    selected_files = []

    def handle_walk_error(error):
        raise error

    for current_root, directories, files in os.walk(
        root,
        topdown=True,
        followlinks=False,
        onerror=handle_walk_error,
    ):

        current_path = Path(current_root)

        # Remove ignored directories and symbolic links
        directories[:] = sorted(
            directory
            for directory in directories
            if directory not in IGNORED_DIRECTORIES
            and not (current_path / directory).is_symlink()
        )

        for filename in files:

            file_path = current_path / filename

            # Ignore symbolic links
            if file_path.is_symlink():
                continue

            # Only process regular files
            if not file_path.is_file():
                continue

            # Apply filename and extension filtering
            if not _should_include_file(file_path):
                continue

            # Convert absolute path into relative path
            relative_path = file_path.relative_to(root)

            selected_files.append(relative_path.as_posix())

    # Ensure deterministic output
    return sorted(selected_files)
