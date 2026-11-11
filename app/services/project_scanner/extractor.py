
from pathlib import Path, PurePosixPath
from .scanner import prioritize_files
MAX_FILE_SIZE = 1 * 1024 * 1024
MAX_TOTAL_SIZE = 5 * 1024 * 1024


def extract_file_contents(
    project_root: str | Path,
    selected_files: list[str],
) -> dict:

    root = Path(project_root).resolve()

    if not root.is_dir():
        raise NotADirectoryError(f"Invalid project directory: {root}")

    extracted_contents = {}
    pending_files = []
    skipped_files = {}
    total_size = 0

    for relative_path in prioritize_files(selected_files):

        relative = PurePosixPath(relative_path)

        # Validate path
        if relative.is_absolute() or ".." in relative.parts:
            skipped_files[relative_path] = "Unsafe path"
            continue

        file_path = root.joinpath(*relative.parts)

        # Reject symbolic links
        if file_path.is_symlink():
            skipped_files[relative_path] = "Symbolic link"
            continue

        try:
            resolved_path = file_path.resolve(strict=True)

            if not resolved_path.is_relative_to(root):
                skipped_files[relative_path] = "Path outside project"
                continue

            if not resolved_path.is_file():
                skipped_files[relative_path] = "Not a regular file"
                continue

            file_size = resolved_path.stat().st_size

            # Individual file limit
            if file_size > MAX_FILE_SIZE:
                skipped_files[relative_path] = "Exceeds 1 MB file limit"
                continue

            # Total extraction budget
            if total_size + file_size > MAX_TOTAL_SIZE:
                pending_files.append(relative.as_posix())
                continue

            content_bytes = resolved_path.read_bytes()

            if len(content_bytes) > MAX_FILE_SIZE:
                skipped_files[relative_path] = "File grew beyond size limit"
                continue

            if b"\x00" in content_bytes:
                skipped_files[relative_path] = "Binary file"
                continue

            content = content_bytes.decode("utf-8-sig")

        except (OSError, UnicodeDecodeError, RuntimeError):
            skipped_files[relative_path] = "Unable to read file"
            continue

        # Store extracted content
        if total_size + len(content_bytes) > MAX_TOTAL_SIZE:
            pending_files.append(relative.as_posix())
            continue

        extracted_contents[relative.as_posix()] = content
        total_size += len(content_bytes)

    return {
        "contents": extracted_contents,
        "pending": pending_files,
        "skipped": skipped_files,
        "total_size": total_size,
    }
