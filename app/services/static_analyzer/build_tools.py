
from pathlib import PurePosixPath


BUILD_TOOL_RULES = {
    # Python
    "requirements.txt": ("pip", "Python dependency manifest"),
    "poetry.lock": ("poetry", "Poetry lock file"),
    "Pipfile": ("pipenv", "Pipenv dependency manifest"),
    "Pipfile.lock": ("pipenv", "Pipenv lock file"),
    "uv.lock": ("uv", "uv lock file"),

    # JavaScript / TypeScript
    "package-lock.json": ("npm", "npm lock file"),
    "yarn.lock": ("yarn", "Yarn lock file"),
    "pnpm-lock.yaml": ("pnpm", "pnpm lock file"),
    "bun.lock": ("bun", "Bun lock file"),
    "bun.lockb": ("bun", "Bun lock file"),

    # Java
    "pom.xml": ("maven", "Maven project configuration"),
    "build.gradle": ("gradle", "Gradle build configuration"),
    "build.gradle.kts": ("gradle", "Gradle Kotlin build configuration"),
    "gradlew": ("gradle", "Gradle wrapper"),
}


def detect_build_tools(extractor_output: dict) -> dict:
    """
    Detect build tools and package managers using project files.
    """

    contents = extractor_output.get("contents", {})

    detected_tools = {}

    for relative_path in contents:
        file_path = PurePosixPath(relative_path)
        filename = file_path.name

        rule = BUILD_TOOL_RULES.get(filename)

        if rule is None:
            continue

        tool_name, reason = rule

        detected_tools.setdefault(tool_name, [])

        evidence = {
            "file": relative_path,
            "reason": reason
        }

        if evidence not in detected_tools[tool_name]:
            detected_tools[tool_name].append(evidence)

    # Detect Python build backends from pyproject.toml
    for relative_path, content in contents.items():
        file_path = PurePosixPath(relative_path)

        if file_path.name.lower() != "pyproject.toml":
            continue

        try:
            import tomllib

            data = tomllib.loads(content)

            build_system = data.get("build-system", {})
            backend = build_system.get("build-backend", "")

            backend_map = {
                "setuptools.build_meta": "setuptools",
                "poetry.core.masonry.api": "poetry",
                "hatchling.build": "hatch",
                "flit_core.buildapi": "flit",
                "pdm.backend": "pdm",
                "maturin": "maturin",
            }

            for backend_identifier, tool_name in backend_map.items():

                if backend.startswith(backend_identifier):
                    detected_tools.setdefault(tool_name, [])

                    evidence = {
                        "file": relative_path,
                        "reason": (
                            f"Python build backend: {backend}"
                        )
                    }

                    if evidence not in detected_tools[tool_name]:
                        detected_tools[tool_name].append(evidence)

        except (tomllib.TOMLDecodeError, AttributeError):
            continue

    return {
        "build_tools": sorted(detected_tools.keys()),
        "evidence": detected_tools
    }
