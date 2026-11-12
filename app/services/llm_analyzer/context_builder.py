
from pathlib import PurePosixPath
from typing import Any

from app.services.project_scanner.scanner import prioritize_files
from app.utils.redaction import is_sensitive_file, redact_secrets


MAX_FILE_CHARS = 12000
MAX_TOTAL_CHARS = 48000

TRUNCATION_MARKER = "\n\n[FILE TRUNCATED]"

# Below this many remaining characters a file is omitted rather than
# included as a meaningless fragment.
MIN_PARTIAL_FILE_CHARS = 1000

# Listing every omitted file could itself exceed the budget.
MAX_OMITTED_FILES_LISTED = 100

# Lock files are large and add nothing beyond their existence,
# which the static analysis already reports.
LOCK_FILENAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "bun.lock", "bun.lockb", "poetry.lock", "pipfile.lock",
    "uv.lock", "cargo.lock", "composer.lock", "gemfile.lock",
    "go.sum",
}


def _truncate(content: str, limit: int) -> str:
    return content[:max(limit, 0)] + TRUNCATION_MARKER


def build_llm_context(
    static_analysis: dict[str, Any],
    file_contents: dict[str, str],
    project_metadata: dict[str, Any] | None = None,
    max_file_chars: int = MAX_FILE_CHARS,
    max_total_chars: int = MAX_TOTAL_CHARS,
) -> dict[str, Any]:
    """
    Build the structured context sent to the LLM analyzer.

    Files are added in scanner priority order (manifests, entry
    points, other sources, then tests/docs) until the total character
    budget is reached. Sensitive files are withheld, lock files are
    skipped, secrets are redacted and large files are truncated.
    """

    source_files = {}
    truncated_files = []
    redacted_files = []
    omitted_files = {}
    total_chars = 0

    for file_path in prioritize_files(list(file_contents)):

        content = file_contents[file_path]

        if not isinstance(content, str):
            continue

        filename = PurePosixPath(file_path).name.lower()

        if is_sensitive_file(file_path):
            omitted_files[file_path] = "sensitive file withheld"
            continue

        if filename in LOCK_FILENAMES:
            omitted_files[file_path] = "lock file"
            continue

        redacted = redact_secrets(content, file_path)

        if redacted != content:
            redacted_files.append(file_path)

        content = redacted

        if len(content) > max_file_chars:
            content = _truncate(content, max_file_chars)
            truncated_files.append(file_path)

        remaining = max_total_chars - total_chars

        if len(content) > remaining:

            if remaining < MIN_PARTIAL_FILE_CHARS:
                omitted_files[file_path] = "context budget exceeded"
                continue

            content = _truncate(
                content,
                remaining - len(TRUNCATION_MARKER),
            )

            if file_path not in truncated_files:
                truncated_files.append(file_path)

        source_files[file_path] = content
        total_chars += len(content)

    listed_omissions = dict(
        list(omitted_files.items())[:MAX_OMITTED_FILES_LISTED]
    )

    context = {
        "project_metadata": project_metadata or {},
        "static_analysis": static_analysis,
        "source_files": source_files,
        "context_summary": {
            "included_files": len(source_files),
            "total_chars": total_chars,
            "truncated_files": truncated_files,
            "redacted_files": redacted_files,
            "omitted_files": listed_omissions,
            "omitted_file_count": len(omitted_files),
        },
    }

    return context
