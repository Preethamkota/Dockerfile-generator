
import json
from pathlib import PurePosixPath


def _find_file(contents: dict, filename: str) -> str | None:
    """Find a file by its basename."""

    for relative_path in contents:
        if PurePosixPath(relative_path).name.lower() == filename.lower():
            return relative_path

    return None


def _python_module_from_path(relative_path: str) -> str:
    """Convert app/main.py into app.main."""

    path = PurePosixPath(relative_path)

    module_parts = list(path.with_suffix("").parts)

    if module_parts and module_parts[-1] == "__init__":
        module_parts.pop()

    return ".".join(module_parts)


def detect_startup_commands(
    extractor_output: dict,
    framework_output: dict | None = None,
    entrypoint_output: dict | None = None,
    build_tool_output: dict | None = None,
) -> dict:
    """
    Detect explicit and inferred application startup commands.
    """

    contents = extractor_output.get("contents", {})

    frameworks = {
        framework.lower()
        for framework in (
            framework_output.get("frameworks", [])
            if framework_output else []
        )
    }

    build_tools = set(
        build_tool_output.get("build_tools", [])
        if build_tool_output else []
    )

    entrypoints = (
        entrypoint_output.get("entrypoints", [])
        if entrypoint_output else []
    )

    candidates = []

    def add_candidate(command, source, confidence, reason):
        candidate = {
            "command": command,
            "source": source,
            "confidence": confidence,
            "reason": reason,
        }

        if candidate not in candidates:
            candidates.append(candidate)

    # --------------------------------------------------
    # 1. JavaScript / TypeScript: package.json scripts
    # --------------------------------------------------

    for relative_path, content in contents.items():

        if PurePosixPath(relative_path).name.lower() != "package.json":
            continue

        try:
            package_data = json.loads(content)

        except (json.JSONDecodeError, TypeError):
            continue

        if not isinstance(package_data, dict):
            continue

        scripts = package_data.get("scripts", {})

        if not isinstance(scripts, dict):
            continue

        for script_name in ("start", "dev", "serve"):

            script_command = scripts.get(script_name)

            if isinstance(script_command, str) and script_command.strip():

                add_candidate(
                    f"npm run {script_name}",
                    "package.json",
                    "high",
                    f"Found '{script_name}' script in {relative_path}",
                )

    # --------------------------------------------------
    # 2. Python: FastAPI
    # --------------------------------------------------

    if "fastapi" in frameworks:

        for entrypoint in entrypoints:

            if entrypoint.get("language") != "python":
                continue

            module = _python_module_from_path(
                entrypoint["file"]
            )

            add_candidate(
                f"uvicorn {module}:app --host 0.0.0.0 --port 8000",
                "inference",
                "medium",
                "FastAPI framework and Python entry point detected",
            )

    # --------------------------------------------------
    # 3. Python: Django
    # --------------------------------------------------

    django_manage = _find_file(contents, "manage.py")

    if "django" in frameworks and django_manage:

        add_candidate(
            "python manage.py runserver 0.0.0.0:8000",
            "inference",
            "medium",
            "Django framework and manage.py detected",
        )

    # --------------------------------------------------
    # 4. Python: Flask
    # --------------------------------------------------

    if "flask" in frameworks:

        flask_entrypoint = next(
            (
                item["file"]
                for item in entrypoints
                if item.get("language") == "python"
            ),
            None,
        )

        if flask_entrypoint:

            add_candidate(
                "flask run --host=0.0.0.0",
                "inference",
                "medium",
                "Flask framework and Python entry point detected",
            )

    # --------------------------------------------------
    # 5. Generic Python entry point
    # --------------------------------------------------

    if not frameworks.intersection({"fastapi", "django", "flask"}):

        for entrypoint in entrypoints:

            if entrypoint.get("language") != "python":
                continue

            add_candidate(
                f"python {entrypoint['file']}",
                "inference",
                "medium",
                "Python entry point detected",
            )

    # --------------------------------------------------
    # 6. Java: Spring Boot
    # --------------------------------------------------

    if "spring boot" in frameworks:

        if "maven" in build_tools:

            add_candidate(
                "mvn spring-boot:run",
                "inference",
                "medium",
                "Spring Boot and Maven detected",
            )

        if "gradle" in build_tools:

            add_candidate(
                "./gradlew bootRun",
                "inference",
                "medium",
                "Spring Boot and Gradle detected",
            )

    return {
        "startup_commands": candidates
    }
