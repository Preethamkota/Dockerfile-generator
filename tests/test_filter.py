
from app.services.project_scanner.filter import (
    filter_project_files
)


def test_filter_project_files():

    discovered_files = [
        "app/main.py",
        "app/routes.py",
        "app/logo.png",
        "requirements.txt",
        "README.md",
        "Dockerfile",
        "node_modules/package.js",
        "app/data.csv",
        "tests/test_main.py",
    ]

    result = filter_project_files(discovered_files)

    expected = [
        "Dockerfile",
        "README.md",
        "app/main.py",
        "app/routes.py",
        "requirements.txt",
        "tests/test_main.py",
    ]

    assert result == expected


def test_filter_removes_duplicates():

    discovered_files = [
        "app/main.py",
        "app/main.py",
    ]

    result = filter_project_files(discovered_files)

    assert result == ["app/main.py"]


def test_filter_empty_list():

    result = filter_project_files([])

    assert result == []
