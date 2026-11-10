
from app.services.project_scanner.extractor import (
    extract_file_contents
)


def test_extract_file_contents(tmp_path):

    # Create sample project.
    app_dir = tmp_path / "app"
    app_dir.mkdir()

    main_file = app_dir / "main.py"
    main_file.write_text(
        "from fastapi import FastAPI\n",
        encoding="utf-8"
    )

    requirements = tmp_path / "requirements.txt"
    requirements.write_text(
        "fastapi\nuvicorn\n",
        encoding="utf-8"
    )

    result = extract_file_contents(
        tmp_path,
        ["app/main.py", "requirements.txt"]
    )

    assert result["contents"]["app/main.py"] == (
        "from fastapi import FastAPI\n"
    )

    assert result["contents"]["requirements.txt"] == (
        "fastapi\nuvicorn\n"
    )

    assert result["skipped"] == {}


def test_skip_large_file(tmp_path):

    large_file = tmp_path / "large.py"

    large_file.write_text(
        "a" * (1024 * 1024 + 1)
    )

    result = extract_file_contents(
        tmp_path,
        ["large.py"]
    )

    assert "large.py" in result["skipped"]


def test_skip_binary_file(tmp_path):

    binary_file = tmp_path / "image.png"

    binary_file.write_bytes(
        b"\x89PNG\x00\x00\x00"
    )

    result = extract_file_contents(
        tmp_path,
        ["image.png"]
    )

    assert result["skipped"]["image.png"] == "Binary file"


def test_skip_unsafe_path(tmp_path):

    result = extract_file_contents(
        tmp_path,
        ["../../etc/passwd"]
    )

    assert result["skipped"]["../../etc/passwd"] == "Unsafe path"
