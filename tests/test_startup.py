
from app.services.static_analyzer.startup import (
    detect_startup_commands
)


def test_detect_fastapi_startup():

    extractor_output = {
        "contents": {
            "app/main.py": "",
        }
    }

    framework_output = {
        "frameworks": ["FastAPI"]
    }

    entrypoint_output = {
        "entrypoints": [
            {
                "file": "app/main.py",
                "language": "python",
                "confidence": "high",
            }
        ]
    }

    result = detect_startup_commands(
        extractor_output,
        framework_output,
        entrypoint_output,
    )

    commands = result["startup_commands"]

    assert any(
        item["command"].startswith("uvicorn app.main:app")
        for item in commands
    )


def test_detect_django_startup():

    extractor_output = {
        "contents": {
            "manage.py": "",
        }
    }

    framework_output = {
        "frameworks": ["Django"]
    }

    result = detect_startup_commands(
        extractor_output,
        framework_output,
    )

    assert any(
        item["command"] == (
            "python manage.py runserver 0.0.0.0:8000"
        )
        for item in result["startup_commands"]
    )


def test_detect_flask_startup():

    extractor_output = {
        "contents": {
            "app.py": "",
        }
    }

    framework_output = {
        "frameworks": ["Flask"]
    }

    entrypoint_output = {
        "entrypoints": [
            {
                "file": "app.py",
                "language": "python",
                "confidence": "high",
            }
        ]
    }

    result = detect_startup_commands(
        extractor_output,
        framework_output,
        entrypoint_output,
    )

    assert any(
        item["command"] == "flask run --host=0.0.0.0"
        for item in result["startup_commands"]
    )


def test_detect_npm_start_script():

    extractor_output = {
        "contents": {
            "package.json": """
{
    "scripts": {
        "start": "node server.js"
    }
}
"""
        }
    }

    result = detect_startup_commands(extractor_output)

    commands = result["startup_commands"]

    assert commands[0]["command"] == "npm run start"
    assert commands[0]["confidence"] == "high"
    assert commands[0]["source"] == "package.json"


def test_detect_npm_dev_script():

    extractor_output = {
        "contents": {
            "package.json": """
{
    "scripts": {
        "dev": "vite"
    }
}
"""
        }
    }

    result = detect_startup_commands(extractor_output)

    assert any(
        item["command"] == "npm run dev"
        for item in result["startup_commands"]
    )


def test_detect_spring_boot_maven():

    extractor_output = {
        "contents": {
            "pom.xml": "",
        }
    }

    framework_output = {
        "frameworks": ["Spring Boot"]
    }

    build_tool_output = {
        "build_tools": ["maven"]
    }

    result = detect_startup_commands(
        extractor_output,
        framework_output,
        build_tool_output=build_tool_output,
    )

    assert any(
        item["command"] == "mvn spring-boot:run"
        for item in result["startup_commands"]
    )


def test_detect_spring_boot_gradle():

    extractor_output = {
        "contents": {
            "build.gradle": "",
        }
    }

    framework_output = {
        "frameworks": ["Spring Boot"]
    }

    build_tool_output = {
        "build_tools": ["gradle"]
    }

    result = detect_startup_commands(
        extractor_output,
        framework_output,
        build_tool_output=build_tool_output,
    )

    assert any(
        item["command"] == "./gradlew bootRun"
        for item in result["startup_commands"]
    )


def test_generic_python_startup():

    extractor_output = {
        "contents": {
            "main.py": "",
        }
    }

    entrypoint_output = {
        "entrypoints": [
            {
                "file": "main.py",
                "language": "python",
                "confidence": "high",
            }
        ]
    }

    result = detect_startup_commands(
        extractor_output,
        entrypoint_output=entrypoint_output,
    )

    assert result["startup_commands"][0]["command"] == (
        "python main.py"
    )


def test_unknown_startup_command():

    extractor_output = {
        "contents": {
            "models.py": "",
            "utils.py": "",
        }
    }

    result = detect_startup_commands(extractor_output)

    assert result["startup_commands"] == []


def test_invalid_package_json():

    extractor_output = {
        "contents": {
            "package.json": "{ invalid json",
        }
    }

    result = detect_startup_commands(extractor_output)

    assert result["startup_commands"] == []
