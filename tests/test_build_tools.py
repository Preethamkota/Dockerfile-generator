
from app.services.static_analyzer.build_tools import (
    detect_build_tools
)


def test_detect_python_pip():

    extractor_output = {
        "contents": {
            "requirements.txt": "fastapi\nuvicorn"
        }
    }

    result = detect_build_tools(extractor_output)

    assert "pip" in result["build_tools"]


def test_detect_poetry():

    extractor_output = {
        "contents": {
            "poetry.lock": ""
        }
    }

    result = detect_build_tools(extractor_output)

    assert "poetry" in result["build_tools"]


def test_detect_pipenv():

    extractor_output = {
        "contents": {
            "Pipfile": "",
            "Pipfile.lock": ""
        }
    }

    result = detect_build_tools(extractor_output)

    assert "pipenv" in result["build_tools"]


def test_detect_uv():

    extractor_output = {
        "contents": {
            "uv.lock": ""
        }
    }

    result = detect_build_tools(extractor_output)

    assert "uv" in result["build_tools"]


def test_detect_npm():

    extractor_output = {
        "contents": {
            "package.json": "{}",
            "package-lock.json": "{}"
        }
    }

    result = detect_build_tools(extractor_output)

    assert "npm" in result["build_tools"]


def test_detect_yarn():

    extractor_output = {
        "contents": {
            "package.json": "{}",
            "yarn.lock": ""
        }
    }

    result = detect_build_tools(extractor_output)

    assert "yarn" in result["build_tools"]


def test_detect_pnpm():

    extractor_output = {
        "contents": {
            "pnpm-lock.yaml": ""
        }
    }

    result = detect_build_tools(extractor_output)

    assert "pnpm" in result["build_tools"]


def test_detect_bun():

    extractor_output = {
        "contents": {
            "bun.lock": ""
        }
    }

    result = detect_build_tools(extractor_output)

    assert "bun" in result["build_tools"]


def test_detect_maven():

    extractor_output = {
        "contents": {
            "pom.xml": "<project></project>"
        }
    }

    result = detect_build_tools(extractor_output)

    assert "maven" in result["build_tools"]


def test_detect_gradle():

    extractor_output = {
        "contents": {
            "build.gradle": ""
        }
    }

    result = detect_build_tools(extractor_output)

    assert "gradle" in result["build_tools"]


def test_detect_multiple_build_tools():

    extractor_output = {
        "contents": {
            "requirements.txt": "",
            "package-lock.json": "{}",
            "pom.xml": "<project></project>"
        }
    }

    result = detect_build_tools(extractor_output)

    assert "pip" in result["build_tools"]
    assert "npm" in result["build_tools"]
    assert "maven" in result["build_tools"]


def test_detect_python_build_backend():

    extractor_output = {
        "contents": {
            "pyproject.toml": """
[build-system]
requires = ["poetry-core"]
build-backend = "poetry.core.masonry.api"
"""
        }
    }

    result = detect_build_tools(extractor_output)

    assert "poetry" in result["build_tools"]


def test_no_build_tools():

    extractor_output = {
        "contents": {
            "main.py": "",
            "app.js": ""
        }
    }

    result = detect_build_tools(extractor_output)

    assert result["build_tools"] == []
    assert result["evidence"] == {}


def test_build_tool_evidence():

    extractor_output = {
        "contents": {
            "package-lock.json": "{}"
        }
    }

    result = detect_build_tools(extractor_output)

    assert "npm" in result["evidence"]

    evidence = result["evidence"]["npm"]

    assert evidence[0]["file"] == "package-lock.json"
