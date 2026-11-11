
from app.services.static_analyzer import analyze_static_project


def test_complete_static_analysis():

    extractor_output = {
        "contents": {
            "app/main.py": "from fastapi import FastAPI",
            "requirements.txt": "fastapi\nuvicorn",
            "pyproject.toml": "",
            ".env.example": "PORT=",
            "Dockerfile": "FROM python:3.14",
            ".dockerignore": "venv",
        },
        "skipped": {},
    }

    framework_output = {
        "frameworks": ["FastAPI"],
        "servers": ["Uvicorn"],
        "libraries": [],
    }

    result = analyze_static_project(
        extractor_output,
        framework_output,
    )

    # Entry point
    assert result["entrypoints"][0]["file"] == "app/main.py"

    # Project type
    assert "api" in result["project_types"]

    # Build tools
    assert "pip" in result["build_tools"]

    # Configuration
    assert ".env.example" in (
        result["configuration_files"]["environment"]
    )

    # Docker files
    assert "Dockerfile" in result["dockerfiles"]
    assert result["has_docker_configuration"] is True

    # Startup command
    assert any(
        item["command"].startswith("uvicorn app.main:app")
        for item in result["startup_commands"]
    )


def test_static_analysis_without_frameworks():

    extractor_output = {
        "contents": {
            "main.py": "",
            "requirements.txt": "",
        },
        "skipped": {},
    }

    result = analyze_static_project(extractor_output)

    assert result["entrypoints"][0]["file"] == "main.py"
    assert result["build_tools"] == ["pip"]

    assert result["startup_commands"][0]["command"] == (
        "python main.py"
    )


def test_empty_project():

    extractor_output = {
        "contents": {},
        "skipped": {},
    }

    result = analyze_static_project(extractor_output)

    assert result["entrypoints"] == []
    assert result["project_types"] == []
    assert result["build_tools"] == []
    assert result["startup_commands"] == []
    assert result["dockerfiles"] == []
    assert result["has_docker_configuration"] is False


def test_multiple_project_types():

    extractor_output = {
        "contents": {
            "backend/main.py": "",
            "frontend/package.json": """
{
    "scripts": {
        "start": "vite"
    }
}
""",
            "worker.py": "",
        },
        "skipped": {},
    }

    framework_output = {
        "frameworks": ["FastAPI", "React"],
    }

    result = analyze_static_project(
        extractor_output,
        framework_output,
    )

    assert "api" in result["project_types"]
    assert "web_application" in result["project_types"]
    assert "background_worker" in result["project_types"]

    assert len(result["startup_commands"]) >= 1



def test_static_analysis_preserves_evidence():

    extractor_output = {
        "contents": {
            "app/main.py": "",
            "requirements.txt": "",
        },
        "skipped": {},
    }

    framework_output = {
        "frameworks": ["FastAPI"],
    }

    result = analyze_static_project(
        extractor_output,
        framework_output,
    )

    assert "pip" in result["build_tool_evidence"]

    assert "api" in result["project_type_evidence"]

    assert len(
        result["project_type_evidence"]["api"]
    ) > 0
