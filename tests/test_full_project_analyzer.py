
from pathlib import Path

from app.services.project_scanner.scanner import scan_project
from app.services.project_scanner.extractor import extract_file_contents

from app.services.language_detector.detector import detect_languages

from app.services.framework_detector import analyze_dependencies

from app.services.static_analyzer import analyze_static_project


def test_complete_project_analyzer_pipeline(tmp_path: Path):

    # -----------------------------------------
    # 1. Create a sample FastAPI project
    # -----------------------------------------

    project_root = tmp_path / "sample_project"

    app_directory = project_root / "app"
    app_directory.mkdir(parents=True)

    (app_directory / "main.py").write_text(
        """
from fastapi import FastAPI

app = FastAPI()

@app.get("/")
def home():
    return {"message": "Hello World"}
""",
        encoding="utf-8",
    )

    (project_root / "requirements.txt").write_text(
        """
fastapi
uvicorn
""",
        encoding="utf-8",
    )

    (project_root / "pyproject.toml").write_text(
        """
[project]
name = "sample-project"
version = "1.0.0"
dependencies = [
    "fastapi",
    "uvicorn"
]
""",
        encoding="utf-8",
    )

    (project_root / "Dockerfile").write_text(
        """
FROM python:3.14
WORKDIR /app
""",
        encoding="utf-8",
    )

    (project_root / ".dockerignore").write_text(
        """
.venv
__pycache__
""",
        encoding="utf-8",
    )

    # -----------------------------------------
    # 2. Project Scanner
    # -----------------------------------------

    selected_files = scan_project(project_root)

    assert "app/main.py" in selected_files
    assert "requirements.txt" in selected_files
    assert "pyproject.toml" in selected_files
    assert "Dockerfile" in selected_files

    # -----------------------------------------
    # 3. Content Extractor
    # -----------------------------------------

    extractor_output = extract_file_contents(
        project_root,
        selected_files,
    )

    assert "app/main.py" in extractor_output["contents"]
    assert "requirements.txt" in extractor_output["contents"]

    # -----------------------------------------
    # 4. Language Detector
    # -----------------------------------------

    language_output = detect_languages(extractor_output)

    assert "Python" in language_output["languages"]

    # -----------------------------------------
    # 5. Framework Detector
    # -----------------------------------------

    framework_output = analyze_dependencies(
        extractor_output
    )

    assert "FastAPI" in framework_output["frameworks"]
    assert "Uvicorn" in framework_output["servers"]

    # -----------------------------------------
    # 6. Static Analyzer
    # -----------------------------------------

    static_output = analyze_static_project(
        extractor_output,
        framework_output,
    )

    # Entry point
    assert any(
        item["file"] == "app/main.py"
        for item in static_output["entrypoints"]
    )

    # Project type
    assert "api" in static_output["project_types"]

    # Build tools
    assert "pip" in static_output["build_tools"]

    # Docker configuration
    assert "Dockerfile" in static_output["dockerfiles"]
    assert ".dockerignore" in static_output["dockerignore_files"]

    assert static_output["has_docker_configuration"] is True

    # Startup command
    assert any(
        item["command"].startswith(
            "uvicorn app.main:app"
        )
        for item in static_output["startup_commands"]
    )
