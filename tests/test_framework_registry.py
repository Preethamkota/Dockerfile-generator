
from app.services.framework_detector.registry import (
    FRAMEWORK_REGISTRY,
    PYTHON_REGISTRY,
    JAVASCRIPT_REGISTRY,
    JAVA_REGISTRY,
)


def test_python_registry():

    assert PYTHON_REGISTRY["fastapi"]["name"] == "FastAPI"
    assert PYTHON_REGISTRY["django"]["category"] == "framework"
    assert PYTHON_REGISTRY["sqlalchemy"]["category"] == "library"


def test_javascript_registry():

    assert JAVASCRIPT_REGISTRY["express"]["name"] == "Express"
    assert JAVASCRIPT_REGISTRY["next"]["name"] == "Next.js"
    assert JAVASCRIPT_REGISTRY["mongoose"]["category"] == "library"


def test_java_registry():

    dependency = "org.springframework.boot:spring-boot-starter-web"

    assert JAVA_REGISTRY[dependency]["name"] == "Spring Boot"


def test_combined_registry():

    assert "fastapi" in FRAMEWORK_REGISTRY
    assert "express" in FRAMEWORK_REGISTRY

    assert (
        "org.springframework.boot:spring-boot-starter-web"
        in FRAMEWORK_REGISTRY
    )


def test_registry_entries_have_required_fields():

    for package, metadata in FRAMEWORK_REGISTRY.items():

        assert "name" in metadata
        assert "category" in metadata

        assert isinstance(metadata["name"], str)
        assert isinstance(metadata["category"], str)
