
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


from app.services.project_scanner import extractor


def test_priority_based_extraction(tmp_path, monkeypatch):

    # Keep limits small for testing
    monkeypatch.setattr(extractor, "MAX_FILE_SIZE", 10)
    monkeypatch.setattr(extractor, "MAX_TOTAL_SIZE", 10)

    (tmp_path / "app").mkdir()

    # Create project files
    (tmp_path / "requirements.txt").write_text("123456")
    (tmp_path / "app" / "main.py").write_text("abcdef")
    (tmp_path / "app" / "routes.py").write_text("1234")
    (tmp_path / "README.md").write_text("abcdef")

    # Deliberately provide files in the wrong order
    selected_files = [
        "README.md",
        "app/routes.py",
        "app/main.py",
        "requirements.txt",
    ]

    result = extractor.extract_file_contents(
        tmp_path,
        selected_files
    )

    # Priority 0 file gets extracted first
    assert "requirements.txt" in result["contents"]

    # Priority 1 file cannot fit in remaining budget
    assert "app/main.py" in result["pending"]

    # Priority 2 file fits in the remaining 4 bytes
    assert "app/routes.py" in result["contents"]

    # Priority 3 file remains pending
    assert "README.md" in result["pending"]

    assert result["total_size"] == 10


def test_files_exceeding_total_budget_are_pending(tmp_path, monkeypatch):

    import app.services.project_scanner.extractor as extractor

    monkeypatch.setattr(extractor, "MAX_FILE_SIZE", 1024)
    monkeypatch.setattr(extractor, "MAX_TOTAL_SIZE", 100)

    (tmp_path / "main.py").write_text("A" * 60)
    (tmp_path / "database.py").write_text("B" * 60)

    result = extractor.extract_file_contents(
        tmp_path,
        ["main.py", "database.py"],
    )

    assert "main.py" in result["contents"]
    assert "database.py" in result["pending"]
    assert result["total_size"] == 60
