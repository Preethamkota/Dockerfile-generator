
from app.services.static_analyzer.project_type import (
    detect_project_types
)


def test_detect_api_project():

    extractor_output = {
        "contents": {
            "app/main.py": "",
            "requirements.txt": ""
        }
    }

    framework_output = {
        "frameworks": ["FastAPI"]
    }

    result = detect_project_types(
        extractor_output,
        framework_output
    )

    assert "api" in result["project_types"]


def test_detect_web_application():

    extractor_output = {
        "contents": {
            "src/App.tsx": "",
            "package.json": ""
        }
    }

    framework_output = {
        "frameworks": ["React"]
    }

    result = detect_project_types(
        extractor_output,
        framework_output
    )

    assert "web_application" in result["project_types"]


def test_detect_background_worker():

    extractor_output = {
        "contents": {
            "worker.py": "",
            "tasks.py": ""
        }
    }

    result = detect_project_types(extractor_output)

    assert "background_worker" in result["project_types"]


def test_detect_cli_application():

    extractor_output = {
        "contents": {
            "cli.py": "",
            "utils.py": ""
        }
    }

    result = detect_project_types(extractor_output)

    assert "cli" in result["project_types"]


def test_detect_python_library():

    extractor_output = {
        "contents": {
            "pyproject.toml": "",
            "package/module.py": ""
        }
    }

    result = detect_project_types(extractor_output)

    assert "library" in result["project_types"]


def test_multiple_project_types():

    extractor_output = {
        "contents": {
            "worker.py": "",
            "cli.py": ""
        }
    }

    framework_output = {
        "frameworks": ["FastAPI", "React"]
    }

    result = detect_project_types(
        extractor_output,
        framework_output
    )

    assert "api" in result["project_types"]
    assert "web_application" in result["project_types"]
    assert "background_worker" in result["project_types"]
    assert "cli" in result["project_types"]


def test_unknown_project_type():

    extractor_output = {
        "contents": {
            "models.py": "",
            "utils.py": ""
        }
    }

    result = detect_project_types(extractor_output)

    assert result["project_types"] == []
    assert result["evidence"] == {}


def test_project_type_evidence():

    extractor_output = {
        "contents": {
            "app.py": ""
        }
    }

    framework_output = {
        "frameworks": ["FastAPI"]
    }

    result = detect_project_types(
        extractor_output,
        framework_output
    )

    assert "api" in result["evidence"]
    assert len(result["evidence"]["api"]) > 0
