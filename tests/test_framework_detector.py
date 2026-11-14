
from app.services.framework_detector.detector import (
    parse_requirement,
    parse_requirements_txt,
    parse_pyproject_toml,
    extract_python_dependencies,
)

from app.services.framework_detector.detector import (
    parse_pom_xml,
    parse_gradle,
    extract_java_dependencies,
)

def test_parse_requirement():
    assert parse_requirement("fastapi>=0.100") == "fastapi"
    assert parse_requirement("SQLAlchemy==2.0") == "sqlalchemy"
    assert parse_requirement("uvicorn[standard]") == "uvicorn"


def test_parse_requirements_txt():
    content = """
fastapi>=0.100
uvicorn[standard]
SQLAlchemy==2.0.0

# This is a comment
"""

    result = parse_requirements_txt(content)

    assert result == [
        "fastapi",
        "sqlalchemy",
        "uvicorn"
    ]


def test_parse_pyproject_toml():
    content = """
[project]
name = "sample-project"
dependencies = [
    "fastapi>=0.100",
    "uvicorn",
    "sqlalchemy>=2.0"
]
"""

    result = parse_pyproject_toml(content)

    assert result == [
        "fastapi",
        "sqlalchemy",
        "uvicorn"
    ]


def test_extract_python_dependencies():
    extractor_output = {
        "contents": {
            "requirements.txt": """
fastapi
uvicorn
""",
            "backend/pyproject.toml": """
[project]
dependencies = [
    "sqlalchemy",
    "fastapi"
]
"""
        },
        "skipped": {}
    }

    result = extract_python_dependencies(extractor_output)

    assert result["dependencies"] == [
        "fastapi",
        "sqlalchemy",
        "uvicorn"
    ]

    assert "requirements.txt" in result["evidence"]["fastapi"]
    assert "backend/pyproject.toml" in result["evidence"]["fastapi"]


def test_empty_dependencies():
    result = extract_python_dependencies({
        "contents": {},
        "skipped": {}
    })

    assert result["dependencies"] == []
    assert result["evidence"] == {}


def test_invalid_pyproject():
    result = parse_pyproject_toml("invalid = [")

    assert result == []



from app.services.framework_detector.detector import (
    parse_package_json,
    extract_javascript_dependencies,
)


def test_parse_package_json():

    content = """
    {
        "dependencies": {
            "express": "^5.0.0",
            "mongoose": "^8.0.0"
        },
        "devDependencies": {
            "typescript": "^5.0.0",
            "nodemon": "^3.0.0"
        },
        "optionalDependencies": {
            "fsevents": "^2.3.0"
        },
        "peerDependencies": {
            "react": "^19.0.0"
        }
    }
    """

    result = parse_package_json(content)

    assert result["dependencies"] == ["express", "mongoose"]
    assert result["dev_dependencies"] == ["nodemon", "typescript"]
    assert result["optional_dependencies"] == ["fsevents"]
    assert result["peer_dependencies"] == ["react"]


def test_extract_javascript_dependencies():

    extractor_output = {
        "contents": {
            "package.json": """
            {
                "dependencies": {
                    "express": "^5.0.0"
                },
                "devDependencies": {
                    "typescript": "^5.0.0"
                }
            }
            """,
            "frontend/package.json": """
            {
                "dependencies": {
                    "react": "^19.0.0"
                }
            }
            """
        },
        "skipped": {}
    }

    result = extract_javascript_dependencies(extractor_output)

    assert result["dependencies"] == [
        "express",
        "react",
        "typescript"
    ]

    assert "package.json" in [
        item["file"] for item in result["evidence"]["express"]
    ]


def test_invalid_package_json():

    result = parse_package_json("{ invalid json")

    assert result == {
        "dependencies": [],
        "dev_dependencies": [],
        "optional_dependencies": [],
        "peer_dependencies": []
    }


def test_empty_package_json():

    result = parse_package_json("{}")

    assert result["dependencies"] == []
    assert result["dev_dependencies"] == []
    assert result["optional_dependencies"] == []
    assert result["peer_dependencies"] == []


def test_parse_pom_xml():

    content = """
    <project xmlns="http://maven.apache.org/POM/4.0.0">
        <dependencies>
            <dependency>
                <groupId>org.springframework.boot</groupId>
                <artifactId>spring-boot-starter-web</artifactId>
                <version>3.3.0</version>
            </dependency>

            <dependency>
                <groupId>org.springframework.boot</groupId>
                <artifactId>spring-boot-starter-data-jpa</artifactId>
            </dependency>
        </dependencies>
    </project>
    """

    result = parse_pom_xml(content)

    assert result == [
        "org.springframework.boot:spring-boot-starter-data-jpa",
        "org.springframework.boot:spring-boot-starter-web"
    ]


def test_invalid_pom_xml():

    result = parse_pom_xml("<project><dependencies>")

    assert result == []


def test_parse_gradle():

    content = """
    dependencies {
        implementation 'org.springframework.boot:spring-boot-starter-web:3.3.0'
        implementation("org.springframework.boot:spring-boot-starter-data-jpa:3.3.0")
        testImplementation("org.junit.jupiter:junit-jupiter:5.10.0")
    }
    """

    result = parse_gradle(content)

    assert result == [
        "org.junit.jupiter:junit-jupiter",
        "org.springframework.boot:spring-boot-starter-data-jpa",
        "org.springframework.boot:spring-boot-starter-web"
    ]


def test_extract_java_dependencies():

    extractor_output = {
        "contents": {
            "pom.xml": """
            <project>
                <dependencies>
                    <dependency>
                        <groupId>org.springframework.boot</groupId>
                        <artifactId>spring-boot-starter-web</artifactId>
                    </dependency>
                </dependencies>
            </project>
            """,

            "build.gradle": """
            dependencies {
                implementation 'org.postgresql:postgresql:42.7.0'
            }
            """
        },
        "skipped": {}
    }

    result = extract_java_dependencies(extractor_output)

    assert "org.springframework.boot:spring-boot-starter-web" in result["dependencies"]

    assert "org.postgresql:postgresql" in result["dependencies"]


def test_empty_java_dependencies():

    result = extract_java_dependencies({
        "contents": {},
        "skipped": {}
    })

    assert result["dependencies"] == []
    assert result["evidence"] == {}


from app.services.framework_detector.detector import (
    extract_dependencies,
)


def test_unified_dependency_extraction():

    extractor_output = {
        "contents": {
            "requirements.txt": """
fastapi
uvicorn
""",

            "package.json": """
{
    "dependencies": {
        "express": "^5.0.0"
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

    result = extract_dependencies(extractor_output)

    assert "fastapi" in result["dependencies"]
    assert "uvicorn" in result["dependencies"]
    assert "express" in result["dependencies"]

    assert (
        "org.springframework.boot:spring-boot-starter-web"
        in result["dependencies"]
    )


def test_unified_empty_extraction():

    result = extract_dependencies({
        "contents": {},
        "skipped": {}
    })

    assert result["dependencies"] == []
    assert result["evidence"] == {}


def test_unified_evidence_structure():

    extractor_output = {
        "contents": {
            "requirements.txt": "fastapi",
            "package.json": """
{
    "dependencies": {
        "express": "^5.0.0"
    }
}
"""
        },
        "skipped": {}
    }

    result = extract_dependencies(extractor_output)

    for evidence_list in result["evidence"].values():
        for evidence in evidence_list:
            assert isinstance(evidence, dict)
            assert "file" in evidence


def test_pipfile_dependencies_are_extracted():

    from app.services.framework_detector.detector import (
        extract_python_dependencies,
        parse_pipfile,
    )

    content = (
        "[[source]]\nurl = 'https://pypi.org/simple'\n\n"
        "[packages]\nFlask = '==3.1.0'\ngunicorn = '*'\n\n"
        "[dev-packages]\npytest = '*'\n"
    )

    assert parse_pipfile(content) == ["flask", "gunicorn", "pytest"]
    assert parse_pipfile("not [valid toml") == []

    result = extract_python_dependencies({"contents": {"Pipfile": content}})

    assert result["evidence"]["flask"] == ["Pipfile"]


def test_pipfile_framework_is_classified():

    from app.services.framework_detector import analyze_dependencies

    result = analyze_dependencies({
        "contents": {"Pipfile": "[packages]\nflask = '*'\n"}
    })

    assert "Flask" in result["frameworks"]


def test_spring_boot_detected_from_gradle_plugin_and_catalog():

    from app.services.framework_detector import analyze_dependencies
    from app.services.framework_detector.detector import parse_gradle, parse_version_catalog

    assert "org.springframework.boot:spring-boot-starter" in parse_gradle(
        'plugins {\n  id("org.springframework.boot") version "3.4.1"\n}'
    )
    assert "org.springframework.boot:spring-boot-starter" in parse_gradle(
        "apply plugin: 'org.springframework.boot'"
    )

    catalog = (
        '[plugins]\nspring-boot = { id = "org.springframework.boot", version = "3.4.1" }\n'
        '[libraries]\n'
        'starter-web = { module = "org.springframework.boot:spring-boot-starter-web" }\n'
        'pg = { group = "org.postgresql", name = "postgresql" }\n'
        'lombok = "org.projectlombok:lombok:1.18.30"\n'
    )
    parsed = parse_version_catalog(catalog)
    assert "org.springframework.boot:spring-boot-starter-web" in parsed
    assert "org.postgresql:postgresql" in parsed
    assert "org.projectlombok:lombok" in parsed
    assert parse_version_catalog("not [toml") == []

    result = analyze_dependencies({"contents": {"gradle/libs.versions.toml": catalog}})
    assert "Spring Boot" in result["frameworks"]


def test_spring_boot_detected_from_maven_parent():

    from app.services.framework_detector import analyze_dependencies

    pom = (
        "<project><parent><groupId>org.springframework.boot</groupId>"
        "<artifactId>spring-boot-starter-parent</artifactId></parent></project>"
    )

    assert "Spring Boot" in analyze_dependencies({"contents": {"pom.xml": pom}})["frameworks"]
