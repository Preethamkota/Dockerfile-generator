
from app.services.framework_detector import analyze_dependencies


def test_complete_framework_analysis():

    extractor_output = {
        "contents": {
            "requirements.txt": """
fastapi
uvicorn
sqlalchemy
""",

            "package.json": """
{
    "dependencies": {
        "express": "^5.0.0",
        "mongoose": "^8.0.0"
    }
}
""",

            "pom.xml": """
<project>
    <dependencies>
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-web</artifactId>
        </dependency>
    </dependencies>
</project>
"""
        },
        "skipped": {}
    }

    result = analyze_dependencies(extractor_output)

    # Dependency extraction
    assert "fastapi" in result["dependencies"]
    assert "express" in result["dependencies"]

    # Framework classification
    assert "FastAPI" in result["frameworks"]
    assert "Express" in result["frameworks"]
    assert "Spring Boot" in result["frameworks"]

    # Server classification
    assert "Uvicorn" in result["servers"]

    # Library classification
    assert "SQLAlchemy" in result["libraries"]
    assert "Mongoose" in result["libraries"]


def test_framework_analysis_with_unknown_dependency():

    extractor_output = {
        "contents": {
            "requirements.txt": """
fastapi
unknown-package
"""
        },
        "skipped": {}
    }

    result = analyze_dependencies(extractor_output)

    assert "FastAPI" in result["frameworks"]

    assert "unknown-package" in result["unknown_dependencies"]


def test_framework_analysis_with_empty_project():

    extractor_output = {
        "contents": {},
        "skipped": {}
    }

    result = analyze_dependencies(extractor_output)

    assert result["dependencies"] == []
    assert result["frameworks"] == []
    assert result["libraries"] == []
    assert result["unknown_dependencies"] == []


def test_dependency_evidence_preservation():

    extractor_output = {
        "contents": {
            "requirements.txt": "fastapi"
        },
        "skipped": {}
    }

    result = analyze_dependencies(extractor_output)

    assert "fastapi" in result["dependency_evidence"]

    assert (
        "FastAPI" in result["evidence"]
    )
