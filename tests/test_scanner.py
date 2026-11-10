
from pathlib import Path

import pytest

from app.services.project_scanner.scanner import scan_project


def test_scan_project(tmp_path):
    # Create a temporary project.
    (tmp_path / "app").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / ".venv").mkdir()

    # Create files.
    (tmp_path / "app" / "main.py").touch()
    (tmp_path / "tests" / "test_main.py").touch()
    (tmp_path / "requirements.txt").touch()

    # This file should be ignored.
    (tmp_path / ".venv" / "ignored.py").touch()

    result = scan_project(tmp_path)

    assert result == [
        "app/main.py",
        "requirements.txt",
        "tests/test_main.py",
    ]


def test_invalid_directory():
    with pytest.raises(FileNotFoundError):
        scan_project("nonexistent_project_directory")


def test_file_instead_of_directory(tmp_path):
    file_path = tmp_path / "example.txt"
    file_path.touch()

    with pytest.raises(NotADirectoryError):
        scan_project(file_path)
