
from app.services.static_analyzer.config_detector import (
    detect_configurations
)


def test_detect_environment_files():

    extractor_output = {
        "contents": {
            ".env": "SECRET_KEY=abc",
            ".env.example": "SECRET_KEY=",
            ".flaskenv": "",
        }
    }

    result = detect_configurations(extractor_output)

    environment_files = result["configuration_files"]["environment"]

    assert ".env" in environment_files
    assert ".env.example" in environment_files
    assert ".flaskenv" in environment_files


def test_detect_application_configurations():

    extractor_output = {
        "contents": {
            "config.py": "",
            "settings.py": "",
            "application.yml": "",
        }
    }

    result = detect_configurations(extractor_output)

    application_files = result["configuration_files"]["application"]

    assert "config.py" in application_files
    assert "settings.py" in application_files
    assert "application.yml" in application_files


def test_detect_build_configurations():

    extractor_output = {
        "contents": {
            "pyproject.toml": "",
            "tsconfig.json": "",
            "vite.config.js": "",
        }
    }

    result = detect_configurations(extractor_output)

    build_files = result["configuration_files"]["build"]

    assert "pyproject.toml" in build_files
    assert "tsconfig.json" in build_files
    assert "vite.config.js" in build_files


def test_detect_tool_configurations():

    extractor_output = {
        "contents": {
            "pytest.ini": "",
            "tox.ini": "",
            "ruff.toml": "",
        }
    }

    result = detect_configurations(extractor_output)

    tool_files = result["configuration_files"]["tool"]

    assert "pytest.ini" in tool_files
    assert "tox.ini" in tool_files
    assert "ruff.toml" in tool_files


def test_detect_nested_configuration_files():

    extractor_output = {
        "contents": {
            "backend/config.py": "",
            "frontend/tsconfig.json": "",
            "backend/.env": "",
        }
    }

    result = detect_configurations(extractor_output)

    assert "backend/config.py" in (
        result["configuration_files"]["application"]
    )

    assert "frontend/tsconfig.json" in (
        result["configuration_files"]["build"]
    )

    assert "backend/.env" in (
        result["configuration_files"]["environment"]
    )


def test_unknown_configuration_file():

    extractor_output = {
        "contents": {
            "main.py": "",
            "routes.py": "",
        }
    }

    result = detect_configurations(extractor_output)

    for files in result["configuration_files"].values():
        assert files == []


def test_empty_project():

    extractor_output = {
        "contents": {},
        "skipped": {},
    }

    result = detect_configurations(extractor_output)

    for files in result["configuration_files"].values():
        assert files == []


def test_configuration_files_are_sorted():

    extractor_output = {
        "contents": {
            "z/config.py": "",
            "a/config.py": "",
            "m/config.py": "",
        }
    }

    result = detect_configurations(extractor_output)

    application_files = result["configuration_files"]["application"]

    assert application_files == sorted(application_files)


def test_environment_values_are_not_returned():

    extractor_output = {
        "contents": {
            ".env": "SECRET_KEY=super-secret-value",
        }
    }

    result = detect_configurations(extractor_output)

    assert "super-secret-value" not in str(result)
    assert ".env" in result["configuration_files"]["environment"]
