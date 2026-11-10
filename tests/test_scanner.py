
import pytest
from pathlib import Path

from app.services.project_scanner.scanner import scan_project


def create_file(root: Path, relative_path: str, content="test content"):
    """Helper to create files inside a temporary project."""
    file_path = root / relative_path
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    return file_path


def test_scan_valid_project(tmp_path):
    """Scanner should discover relevant files in a valid project."""

    create_file(tmp_path, "main.py")
    create_file(tmp_path, "requirements.txt")
    create_file(tmp_path, "README.md")

    result = scan_project(tmp_path)

    assert result == [
        "README.md",
        "main.py",
        "requirements.txt",
    ]


def test_scan_nested_directories(tmp_path):
    """Scanner should recursively discover nested files."""

    create_file(tmp_path, "app/main.py")
    create_file(tmp_path, "app/routes/users.py")
    create_file(tmp_path, "app/models/user.py")

    result = scan_project(tmp_path)

    assert result == [
        "app/main.py",
        "app/models/user.py",
        "app/routes/users.py",
    ]


def test_ignore_directories(tmp_path):
    """Scanner should skip unnecessary directories."""

    create_file(tmp_path, "main.py")
    create_file(tmp_path, ".git/config")
    create_file(tmp_path, "node_modules/package/index.js")
    create_file(tmp_path, "venv/lib/site.py")
    create_file(tmp_path, "__pycache__/module.py")

    result = scan_project(tmp_path)

    assert result == ["main.py"]


def test_filename_based_filtering(tmp_path):
    """Scanner should include important files."""

    create_file(tmp_path, "requirements.txt")
    create_file(tmp_path, "package.json")
    create_file(tmp_path, "pom.xml")
    create_file(tmp_path, "Dockerfile")
    create_file(tmp_path, "Makefile")

    result = scan_project(tmp_path)

    assert result == sorted([
        "requirements.txt",
        "package.json",
        "pom.xml",
        "Dockerfile",
        "Makefile",
    ])


def test_extension_based_filtering(tmp_path):
    """Scanner should include supported source-code extensions."""

    create_file(tmp_path, "main.py")
    create_file(tmp_path, "server.js")
    create_file(tmp_path, "App.java")
    create_file(tmp_path, "main.go")
    create_file(tmp_path, "styles.css")

    result = scan_project(tmp_path)

    assert result == sorted([
        "main.py",
        "server.js",
        "App.java",
        "main.go",
        "styles.css",
    ])


def test_exclude_irrelevant_files(tmp_path):
    """Scanner should exclude irrelevant file extensions."""

    create_file(tmp_path, "main.py")
    create_file(tmp_path, "image.png")
    create_file(tmp_path, "video.mp4")
    create_file(tmp_path, "model.pt")
    create_file(tmp_path, "archive.zip")

    result = scan_project(tmp_path)

    assert result == ["main.py"]


def test_empty_project(tmp_path):
    """Scanner should return an empty list for an empty project."""

    result = scan_project(tmp_path)

    assert result == []


def test_nonexistent_directory(tmp_path):
    """Scanner should raise FileNotFoundError for invalid paths."""

    invalid_path = tmp_path / "does_not_exist"

    with pytest.raises(FileNotFoundError):
        scan_project(invalid_path)


def test_file_instead_of_directory(tmp_path):
    """Scanner should reject a file path instead of a directory."""

    file_path = create_file(tmp_path, "main.py")

    with pytest.raises(NotADirectoryError):
        scan_project(file_path)


def test_relative_paths_only(tmp_path):
    """Scanner should return paths relative to project root."""

    create_file(tmp_path, "app/main.py")

    result = scan_project(tmp_path)

    assert result == ["app/main.py"]

    for path in result:
        assert not Path(path).is_absolute()


def test_deterministic_output(tmp_path):
    """Scanner should always return sorted output."""

    create_file(tmp_path, "zebra.py")
    create_file(tmp_path, "alpha.py")
    create_file(tmp_path, "middle.py")

    result = scan_project(tmp_path)

    assert result == sorted(result)


def test_symbolic_link_exclusion(tmp_path):
    """Scanner should not include symbolic links."""

    create_file(tmp_path, "main.py")
    create_file(tmp_path, "actual.py")

    link_path = tmp_path / "linked.py"

    try:
        link_path.symlink_to(tmp_path / "actual.py")
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not supported on this system")

    result = scan_project(tmp_path)

    assert "linked.py" not in result
    assert "actual.py" in result


def test_case_insensitive_extensions(tmp_path):
    """Scanner should handle uppercase extensions."""

    create_file(tmp_path, "main.PY")
    create_file(tmp_path, "server.JS")

    result = scan_project(tmp_path)

    assert result == ["main.PY", "server.JS"]
