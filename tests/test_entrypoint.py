
from app.services.static_analyzer.entrypoint import (
    detect_entrypoints
)


def test_detect_python_entrypoint():

    extractor_output = {
        "contents": {
            "app/main.py": "from fastapi import FastAPI",
            "app/routes.py": "",
            "requirements.txt": ""
        }
    }

    result = detect_entrypoints(extractor_output)

    assert len(result["entrypoints"]) == 1

    entrypoint = result["entrypoints"][0]

    assert entrypoint["file"] == "app/main.py"
    assert entrypoint["language"] == "python"
    assert entrypoint["confidence"] == "high"


def test_detect_javascript_entrypoint():

    extractor_output = {
        "contents": {
            "server.js": "",
            "routes.js": ""
        }
    }

    result = detect_entrypoints(extractor_output)

    assert result["entrypoints"][0]["file"] == "server.js"
    assert result["entrypoints"][0]["language"] == "javascript"


def test_detect_typescript_entrypoint():

    extractor_output = {
        "contents": {
            "src/main.ts": "",
            "src/routes.ts": ""
        }
    }

    result = detect_entrypoints(extractor_output)

    assert result["entrypoints"][0]["file"] == "src/main.ts"
    assert result["entrypoints"][0]["language"] == "typescript"


def test_detect_java_entrypoint():

    extractor_output = {
        "contents": {
            "src/main/java/com/example/DemoApplication.java": "",
            "src/main/java/com/example/Service.java": ""
        }
    }

    result = detect_entrypoints(extractor_output)

    assert result["entrypoints"][0]["file"].endswith(
        "DemoApplication.java"
    )

    assert result["entrypoints"][0]["language"] == "java"


def test_ignore_test_directories():

    extractor_output = {
        "contents": {
            "tests/main.py": "",
            "src/app.py": ""
        }
    }

    result = detect_entrypoints(extractor_output)

    assert len(result["entrypoints"]) == 1

    assert result["entrypoints"][0]["file"] == "src/app.py"


def test_no_entrypoint():

    extractor_output = {
        "contents": {
            "routes.py": "",
            "models.py": "",
            "requirements.txt": ""
        }
    }

    result = detect_entrypoints(extractor_output)

    assert result["entrypoints"] == []
