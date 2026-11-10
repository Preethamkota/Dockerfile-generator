
from pathlib import PurePosixPath


IMPORTANT_FILES = {
    "requirements.txt",
    "pyproject.toml",
    "Pipfile",
    "poetry.lock",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "Cargo.toml",
    "Cargo.lock",
    "go.mod",
    "go.sum",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "composer.json",
    "Gemfile",
    "Gemfile.lock",
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    ".python-version",
    ".nvmrc",
    "README.md",
}

RELEVANT_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx",
    ".java", ".go", ".rs", ".rb", ".php",
    ".cs", ".cpp", ".c", ".h", ".hpp",
    ".json", ".toml", ".yaml", ".yml",
    ".xml", ".ini", ".cfg", ".txt",
    ".md", ".sh",
}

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


from pathlib import PurePosixPath


def filter_project_files(
    discovered_files: list[str]
) -> list[str]:

    selected_files = []

    for file_path in discovered_files:

        path = PurePosixPath(file_path)

        # Ignore files inside excluded directories.
        if any(
            part in IGNORED_DIRECTORIES
            for part in path.parts[:-1]
        ):
            continue

        filename = path.name
        extension = path.suffix.lower()

        if filename in IMPORTANT_FILES:
            selected_files.append(file_path)

        elif extension in RELEVANT_EXTENSIONS:
            selected_files.append(file_path)

    return sorted(set(selected_files))
