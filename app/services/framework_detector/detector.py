
import re
import tomllib
import json
import xml.etree.ElementTree as ET

def normalize_package_name(name: str) -> str:
    """
    Normalize Python package names.

    Example:
        SQLAlchemy -> sqlalchemy
        python_dateutil -> python-dateutil
    """
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_requirement(requirement: str):
    """
    Extract a package name from a requirement declaration.

    Examples:
        fastapi>=0.100       -> fastapi
        uvicorn[standard]    -> uvicorn
        sqlalchemy==2.0.0    -> sqlalchemy
    """

    requirement = requirement.strip()

    if not requirement or requirement.startswith("#"):
        return None

    # Ignore pip options and editable-install directives
    if requirement.startswith("-"):
        return None

    # Handle direct URL requirements
    if " @ " in requirement:
        requirement = requirement.split(" @ ", 1)[0].strip()

    match = re.match(
        r"^([A-Za-z0-9][A-Za-z0-9._-]*)",
        requirement
    )

    if not match:
        return None

    return normalize_package_name(match.group(1))


def parse_requirements_txt(content: str) -> list[str]:
    """
    Extract package names from requirements.txt.
    """

    dependencies = set()

    for line in content.splitlines():

        # Remove inline comments
        line = line.split("#", 1)[0].strip()

        package = parse_requirement(line)

        if package:
            dependencies.add(package)

    return sorted(dependencies)


def parse_pyproject_toml(content: str) -> list[str]:
    """
    Extract dependencies from pyproject.toml.

    Supports:
        [project]
        dependencies = [...]

        [tool.poetry.dependencies]
    """

    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError:
        return []

    dependencies = set()

    # PEP 621 dependencies
    project = data.get("project", {})

    for dependency in project.get("dependencies", []):
        package = parse_requirement(dependency)

        if package:
            dependencies.add(package)

    # Poetry dependencies
    poetry = data.get("tool", {}).get("poetry", {})

    for name in poetry.get("dependencies", {}):
        if name.lower() == "python":
            continue

        dependencies.add(normalize_package_name(name))

    return sorted(dependencies)


def parse_pipfile(content: str) -> list[str]:
    """
    Extract package names from a Pipfile.

    Supports:
        [packages]
        [dev-packages]
    """

    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError:
        return []

    dependencies = set()

    for section in ("packages", "dev-packages"):

        packages = data.get(section, {})

        if not isinstance(packages, dict):
            continue

        for name in packages:
            dependencies.add(normalize_package_name(name))

    return sorted(dependencies)


def extract_python_dependencies(extractor_output: dict) -> dict:
    """
    Extract Python dependencies from Extractor output.
    """

    contents = extractor_output.get("contents", {})

    dependencies = set()
    evidence = {}

    for file_path, content in contents.items():

        filename = file_path.split("/")[-1].lower()
        parent = file_path.split("/")[-2].lower() if "/" in file_path else ""

        # requirements.txt, requirements-prod.txt, requirements/base.txt
        if (
            filename.endswith(".txt")
            and (filename.startswith("requirements") or parent == "requirements")
        ):

            packages = parse_requirements_txt(content)

        elif filename == "pyproject.toml":

            packages = parse_pyproject_toml(content)

        elif filename == "pipfile":

            packages = parse_pipfile(content)

        else:
            continue

        for package in packages:
            dependencies.add(package)

            evidence.setdefault(package, []).append(file_path)

    return {
        "dependencies": sorted(dependencies),
        "evidence": evidence
    }



def parse_package_json(content: str) -> dict:
    """
    Extract dependencies from package.json.

    Supports:
        dependencies
        devDependencies
        optionalDependencies
        peerDependencies
    """

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return {
            "dependencies": [],
            "dev_dependencies": [],
            "optional_dependencies": [],
            "peer_dependencies": []
        }

    sections = {
        "dependencies": "dependencies",
        "devDependencies": "dev_dependencies",
        "optionalDependencies": "optional_dependencies",
        "peerDependencies": "peer_dependencies"
    }

    result = {}

    for source_key, output_key in sections.items():

        packages = data.get(source_key, {})

        if not isinstance(packages, dict):
            result[output_key] = []
            continue

        result[output_key] = sorted(
            package for package in packages
            if isinstance(package, str)
        )

    return result


def extract_javascript_dependencies(extractor_output: dict) -> dict:
    """
    Extract JavaScript/TypeScript dependencies
    from package.json files.
    """

    contents = extractor_output.get("contents", {})

    all_dependencies = set()
    evidence = {}

    for file_path, content in contents.items():

        filename = file_path.split("/")[-1].lower()

        if filename != "package.json":
            continue

        parsed = parse_package_json(content)

        for section, packages in parsed.items():

            for package in packages:

                all_dependencies.add(package)

                evidence.setdefault(package, []).append({
                    "file": file_path,
                    "section": section
                })

    return {
        "dependencies": sorted(all_dependencies),
        "evidence": evidence
    }


# Build plugins that identify a framework even without a starter dependency.
SPRING_BOOT_MARKER = "org.springframework.boot:spring-boot-starter"
SPRING_BOOT_PLUGIN = "org.springframework.boot"


def parse_pom_xml(content: str) -> list[str]:
    """
    Extract dependencies from Maven pom.xml.

    A spring-boot-starter-parent parent counts as a Spring Boot marker.
    """

    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return []

    dependencies = set()

    parent_group = (root.findtext("{*}parent/{*}groupId") or "").strip()
    parent_artifact = (root.findtext("{*}parent/{*}artifactId") or "").strip()

    if parent_group == SPRING_BOOT_PLUGIN and parent_artifact == "spring-boot-starter-parent":
        dependencies.add(SPRING_BOOT_MARKER)

    # Handle Maven XML namespaces
    for dependency in root.findall(".//{*}dependency"):

        group_id = dependency.findtext("{*}groupId")
        artifact_id = dependency.findtext("{*}artifactId")

        if not group_id or not artifact_id:
            continue

        dependencies.add(
            f"{group_id.strip()}:{artifact_id.strip()}"
        )

    return sorted(dependencies)


def parse_gradle(content: str) -> list[str]:
    """
    Extract external dependencies from Gradle files.

    Supports common Groovy and Kotlin DSL declarations:
        implementation("group:artifact:version")
        implementation 'group:artifact:version'
        api("group:artifact:version")
        testImplementation("group:artifact:version")
    """

    dependencies = set()

    pattern = re.compile(
        r"""
        \b(?:implementation|api|compileOnly|runtimeOnly|
        testImplementation|testRuntimeOnly|testCompileOnly|
        annotationProcessor|kapt)\s*
        \(?\s*['"]([^'"]+)['"]
        """,
        re.VERBOSE
    )

    # Spring Boot plugin: id("org.springframework.boot") / apply plugin: '...'
    if re.search(
        r"""(?:\bid\s*\(?\s*|apply\s+plugin\s*:\s*)['"]org\.springframework\.boot['"]""",
        content,
    ):
        dependencies.add(SPRING_BOOT_MARKER)

    for match in pattern.finditer(content):

        coordinate = match.group(1).strip()

        # External Maven-style dependency coordinates
        parts = coordinate.split(":")

        if len(parts) >= 2:
            group = parts[0].strip()
            artifact = parts[1].strip()

            if group and artifact:
                dependencies.add(f"{group}:{artifact}")

    return sorted(dependencies)


def parse_version_catalog(content: str) -> list[str]:
    """
    Extract coordinates from a Gradle version catalog (libs.versions.toml).

    Supports module = "group:artifact", group/name pairs, plain
    "group:artifact:version" strings and plugin ids.
    """

    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError:
        return []

    dependencies = set()

    for entry in (data.get("libraries") or {}).values():

        if isinstance(entry, str):
            parts = entry.split(":")
        elif isinstance(entry, dict) and entry.get("module"):
            parts = str(entry["module"]).split(":")
        elif isinstance(entry, dict) and entry.get("group") and entry.get("name"):
            parts = [str(entry["group"]), str(entry["name"])]
        else:
            continue

        if len(parts) >= 2 and parts[0] and parts[1]:
            dependencies.add(f"{parts[0].strip()}:{parts[1].strip()}")

    for entry in (data.get("plugins") or {}).values():

        plugin_id = entry.split(":")[0] if isinstance(entry, str) else (
            entry.get("id") if isinstance(entry, dict) else None
        )

        if plugin_id == SPRING_BOOT_PLUGIN:
            dependencies.add(SPRING_BOOT_MARKER)

    return sorted(dependencies)


def extract_java_dependencies(extractor_output: dict) -> dict:
    """
    Extract Java dependencies from Maven and Gradle files.
    """

    contents = extractor_output.get("contents", {})

    dependencies = set()
    evidence = {}

    for file_path, content in contents.items():

        filename = file_path.split("/")[-1].lower()

        if filename == "pom.xml":
            packages = parse_pom_xml(content)

        elif filename in {
            "build.gradle",
            "build.gradle.kts"
        }:
            packages = parse_gradle(content)

        elif filename == "libs.versions.toml":
            packages = parse_version_catalog(content)

        else:
            continue

        for package in packages:

            dependencies.add(package)

            evidence.setdefault(package, []).append(file_path)

    return {
        "dependencies": sorted(dependencies),
        "evidence": evidence
    }



def extract_dependencies(extractor_output: dict) -> dict:
    """
    Unified entry point for dependency extraction.

    Calls Python, JavaScript/TypeScript and Java parsers
    and combines their results.
    """

    python_result = extract_python_dependencies(extractor_output)

    javascript_result = extract_javascript_dependencies(
        extractor_output
    )

    java_result = extract_java_dependencies(extractor_output)

    results = [
        python_result,
        javascript_result,
        java_result
    ]

    all_dependencies = set()
    combined_evidence = {}

    for result in results:

        all_dependencies.update(result["dependencies"])

        for dependency, evidence_list in result["evidence"].items():

            combined_evidence.setdefault(dependency, [])

            for evidence in evidence_list:

                # Normalize evidence into a consistent structure
                if isinstance(evidence, str):
                    evidence = {"file": evidence}

                if evidence not in combined_evidence[dependency]:
                    combined_evidence[dependency].append(evidence)

    return {
        "dependencies": sorted(all_dependencies),
        "evidence": combined_evidence
    }


from app.services.framework_detector.classifier import (
    classify_dependencies
)


def analyze_dependencies(extractor_output: dict) -> dict:
    """
    Unified entry point for framework analysis.

    Performs:
        1. Dependency extraction.
        2. Dependency classification.
        3. Evidence preservation.

    Args:
        extractor_output: Output from Content Extractor.

    Returns:
        Unified dependency and framework analysis.
    """

    # Step 1: Extract dependencies
    dependency_result = extract_dependencies(
        extractor_output
    )

    # Step 2: Classify dependencies
    classification_result = classify_dependencies(
        dependency_result
    )

    # Step 3: Combine results
    return {
        "dependencies": dependency_result["dependencies"],
        "dependency_evidence": dependency_result["evidence"],
        **classification_result
    }
