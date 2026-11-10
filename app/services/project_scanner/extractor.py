
from pathlib import Path, PurePosixPath


MAX_FILE_SIZE = 1 * 1024 * 1024       # 1 MB
MAX_TOTAL_SIZE = 5 * 1024 * 1024      # 5 MB


def extract_file_contents(
    project_root: str | Path,
    selected_files: list[str]
) -> dict:

    root = Path(project_root).resolve()

    if not root.exists() or not root.is_dir():
        raise NotADirectoryError(
            f"Invalid project directory: {root}"
        )

    extracted_contents = {}
    skipped_files = {}

    total_size = 0

    for relative_path in selected_files:

        relative = PurePosixPath(relative_path)

        # Reject absolute paths and path traversal.
        if relative.is_absolute() or ".." in relative.parts:
            skipped_files[relative_path] = "Unsafe path"
            continue

        file_path = root.joinpath(*relative.parts)

        # Reject symbolic links.
        if file_path.is_symlink():
            skipped_files[relative_path] = "Symbolic link"
            continue

        # Resolve and ensure the file stays inside the project.
        try:
            resolved_path = file_path.resolve(strict=True)
        except (FileNotFoundError, OSError, RuntimeError):
            skipped_files[relative_path] = "File not found or inaccessible"
            continue

        if not resolved_path.is_relative_to(root):
            skipped_files[relative_path] = "Path outside project"
            continue

        if not resolved_path.is_file():
            skipped_files[relative_path] = "Not a regular file"
            continue

        file_size = resolved_path.stat().st_size

        if file_size > MAX_FILE_SIZE:
            skipped_files[relative_path] = "File exceeds 1 MB limit"
            continue

        if total_size + file_size > MAX_TOTAL_SIZE:
            skipped_files[relative_path] = "Total extraction limit exceeded"
            continue

        try:
            content_bytes = resolved_path.read_bytes()

            # Basic binary-file detection.
            if b"\x00" in content_bytes:
                skipped_files[relative_path] = "Binary file"
                continue

            content = content_bytes.decode("utf-8-sig")

        except (UnicodeDecodeError, OSError):
            skipped_files[relative_path] = "Unable to decode or read file"
            continue

        extracted_contents[relative_path] = content
        total_size += len(content_bytes)

    return {
        "contents": extracted_contents,
        "skipped": skipped_files
    }
