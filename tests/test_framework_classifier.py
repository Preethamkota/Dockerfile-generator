
from app.services.framework_detector.classifier import (
    classify_dependencies
)


def test_framework_classification():

    dependency_output = {
        "dependencies": [
            "fastapi",
            "express",
            "sqlalchemy",
            "uvicorn"
        ],
        "evidence": {}
    }

    result = classify_dependencies(dependency_output)

    assert result["frameworks"] == [
        "Express",
        "FastAPI"
    ]

    assert result["servers"] == ["Uvicorn"]

    assert result["libraries"] == ["SQLAlchemy"]


def test_multiple_dependencies_same_framework():

    dependency_output = {
        "dependencies": [
            "org.springframework.boot:spring-boot-starter-web",
            "org.springframework.boot:spring-boot-starter-data-jpa",
            "org.springframework.boot:spring-boot-starter-security"
        ],
        "evidence": {}
    }

    result = classify_dependencies(dependency_output)

    assert result["frameworks"] == ["Spring Boot"]


def test_unknown_dependencies():

    dependency_output = {
        "dependencies": [
            "fastapi",
            "some-unknown-package"
        ],
        "evidence": {}
    }

    result = classify_dependencies(dependency_output)

    assert result["frameworks"] == ["FastAPI"]

    assert result["unknown_dependencies"] == [
        "some-unknown-package"
    ]


def test_evidence_preservation():

    dependency_output = {
        "dependencies": ["fastapi"],
        "evidence": {
            "fastapi": [
                {"file": "requirements.txt"},
                {"file": "pyproject.toml"}
            ]
        }
    }

    result = classify_dependencies(dependency_output)

    assert len(result["evidence"]["FastAPI"]) == 2


def test_empty_dependencies():

    result = classify_dependencies({
        "dependencies": [],
        "evidence": {}
    })

    assert result["frameworks"] == []
    assert result["libraries"] == []
    assert result["unknown_dependencies"] == []


def test_all_categories_present():

    result = classify_dependencies({
        "dependencies": [],
        "evidence": {}
    })

    assert "frameworks" in result
    assert "servers" in result
    assert "libraries" in result
    assert "ui_libraries" in result
    assert "language_tooling" in result
    assert "build_tools" in result
    assert "testing_tools" in result
