
import os
from pathlib import Path

IGNORED_DIRECTORIES = {
    ".git", ".hg", ".svn", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".tox", ".venv", "venv", "env",
    "node_modules", ".next", ".nuxt", ".angular",
    "dist", "build", "coverage", ".idea", ".vscode",
}

IMPORTANT_FILENAMES = {
    "dockerfile", "dockerfile.dev",
    "docker-compose.yml", "docker-compose.yaml",
    "compose.yml", "compose.yaml", ".dockerignore",
    "requirements.txt", "pyproject.toml",
    "pipfile", "pipfile.lock", "poetry.lock", "uv.lock",
    "setup.py", "setup.cfg",
    "package.json", "package-lock.json",
    "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb",
    "pom.xml", "build.gradle", "build.gradle.kts",
    "settings.gradle", "settings.gradle.kts",
    "gradle.properties", "cargo.toml", "cargo.lock",
    "go.mod", "go.sum", "gemfile", "gemfile.lock",
    "composer.json", "composer.lock",
    "makefile", "procfile",
    ".nvmrc", ".node-version", ".python-version",
    "tsconfig.json",
}

RELEVANT_EXTENSIONS = {
    ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs",
    ".ts", ".tsx", ".java", ".kt", ".kts",
    ".go", ".rs", ".c", ".cpp", ".h", ".hpp",
    ".cs", ".php", ".rb", ".swift", ".scala",
    ".sh", ".bash", ".sql", ".html", ".css", ".scss",
    ".json", ".yaml", ".yml", ".toml", ".xml",
    ".ini", ".cfg", ".properties", ".md", ".txt",
}

ENTRYPOINT_FILES = {
    "main.py", "app.py", "server.py", "index.py",
    "manage.py", "wsgi.py", "asgi.py",
    "main.js", "server.js", "index.js", "app.js",
    "main.ts", "server.ts", "index.ts", "app.ts",
    "main.go", "main.rs", "main.java",
    "settings.py", "config.py",
    "application.properties", "application.yml",
    "application.yaml",
}

LOW_PRIORITY_DIRECTORIES = {
    "tests", "test", "docs", "examples", "samples",
}

LOW_PRIORITY_FILES = {
    "readme", "readme.md", "readme.txt",
    "changelog.md", "contributing.md",
}


def should_include_file(file_path: Path) -> bool:
    return (
        file_path.name.lower() in IMPORTANT_FILENAMES
        or file_path.suffix.lower() in RELEVANT_EXTENSIONS
    )


def get_priority(file_path: str) -> int:
    path = Path(file_path)
    name = path.name.lower()

    if name in IMPORTANT_FILENAMES:
        return 0

    if name in ENTRYPOINT_FILES:
        return 1

    if (
        name in LOW_PRIORITY_FILES
        or any(
            part.lower() in LOW_PRIORITY_DIRECTORIES
            for part in path.parts[:-1]
        )
    ):
        return 3

    return 2

def prioritize_files(selected_files: list[str]) -> list[str]:
    return sorted(
        selected_files,
        key=lambda path: (
            get_priority(path),
            path.casefold(),
        ),
    )

def scan_project(project_root: str | Path) -> list[str]:
    root = Path(project_root).expanduser()

    if not root.exists():
        raise FileNotFoundError(f"Project not found: {root}")

    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")

    root = root.resolve()
    selected_files = []

    def handle_error(error):
        raise error

    for current_root, directories, files in os.walk(
        root,
        topdown=True,
        followlinks=False,
        onerror=handle_error,
    ):
        current_path = Path(current_root)

        directories[:] = sorted(
            directory for directory in directories
            if directory not in IGNORED_DIRECTORIES
            and not (current_path / directory).is_symlink()
        )

        for filename in files:
            file_path = current_path / filename

            if file_path.is_symlink() or not file_path.is_file():
                continue

            if should_include_file(file_path):
                selected_files.append(
                    file_path.relative_to(root).as_posix()
                )

    return sorted(
        selected_files,
        key=lambda path: (get_priority(path), path.casefold()),
    )
