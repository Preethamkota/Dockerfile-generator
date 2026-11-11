
from app.services.static_analyzer.docker_detector import (
    detect_docker_files
)


def test_detect_dockerfile():

    extractor_output = {
        "contents": {
            "Dockerfile": "FROM python:3.14",
        }
    }

    result = detect_docker_files(extractor_output)

    assert "Dockerfile" in result["dockerfiles"]
    assert result["has_docker_configuration"] is True


def test_detect_dockerfile_variants():

    extractor_output = {
        "contents": {
            "Dockerfile.dev": "",
            "Dockerfile.prod": "",
        }
    }

    result = detect_docker_files(extractor_output)

    assert len(result["dockerfiles"]) == 2


def test_detect_compose_files():

    extractor_output = {
        "contents": {
            "docker-compose.yml": "",
            "compose.yaml": "",
        }
    }

    result = detect_docker_files(extractor_output)

    assert len(result["compose_files"]) == 2


def test_detect_dockerignore():

    extractor_output = {
        "contents": {
            ".dockerignore": "node_modules",
        }
    }

    result = detect_docker_files(extractor_output)

    assert ".dockerignore" in result["dockerignore_files"]


def test_detect_docker_build_config():

    extractor_output = {
        "contents": {
            "docker-bake.hcl": "",
            "docker-bake.json": "",
        }
    }

    result = detect_docker_files(extractor_output)

    assert len(result["build_config_files"]) == 2


def test_detect_nested_docker_files():

    extractor_output = {
        "contents": {
            "backend/Dockerfile": "",
            "frontend/Dockerfile.dev": "",
            "deployment/compose.yaml": "",
        }
    }

    result = detect_docker_files(extractor_output)

    assert "backend/Dockerfile" in result["dockerfiles"]
    assert "frontend/Dockerfile.dev" in result["dockerfiles"]
    assert "deployment/compose.yaml" in result["compose_files"]


def test_no_docker_files():

    extractor_output = {
        "contents": {
            "main.py": "",
            "requirements.txt": "",
        }
    }

    result = detect_docker_files(extractor_output)

    assert result["dockerfiles"] == []
    assert result["compose_files"] == []
    assert result["dockerignore_files"] == []
    assert result["build_config_files"] == []
    assert result["has_docker_configuration"] is False


def test_empty_project():

    extractor_output = {
        "contents": {},
        "skipped": {},
    }

    result = detect_docker_files(extractor_output)

    assert result["has_docker_configuration"] is False


def test_case_insensitive_detection():

    extractor_output = {
        "contents": {
            "DOCKERFILE": "",
            "DOCKER-COMPOSE.YML": "",
        }
    }

    result = detect_docker_files(extractor_output)

    assert "DOCKERFILE" in result["dockerfiles"]
    assert "DOCKER-COMPOSE.YML" in result["compose_files"]


def test_docker_file_results_are_sorted():

    extractor_output = {
        "contents": {
            "z/Dockerfile": "",
            "a/Dockerfile": "",
            "m/Dockerfile": "",
        }
    }

    result = detect_docker_files(extractor_output)

    assert result["dockerfiles"] == sorted(
        result["dockerfiles"]
    )
