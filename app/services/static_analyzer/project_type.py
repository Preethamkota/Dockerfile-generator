
from pathlib import PurePosixPath


API_FRAMEWORKS = {
    "fastapi",
    "flask",
    "django",
    "express",
    "nestjs",
    "fastify",
    "koa",
    "spring boot",
}

WEB_FRAMEWORKS = {
    "react",
    "vue",
    "angular",
    "next.js",
    "django",
}

WORKER_INDICATORS = {
    "worker.py",
    "celery.py",
    "consumer.py",
    "worker.js",
    "consumer.js",
}

CLI_INDICATORS = {
    "cli.py",
    "cli.js",
    "command.py",
    "commands.py",
}


def detect_project_types(
    extractor_output: dict,
    framework_output: dict | None = None,
    entrypoint_output: dict | None = None,
) -> dict:
    """
    Identify likely project types using frameworks and file structure.
    """

    contents = extractor_output.get("contents", {})
    frameworks = set(
        framework_output.get("frameworks", [])
        if framework_output else []
    )

    project_types = set()
    evidence = {}

    def add_type(project_type: str, reason: str):
        project_types.add(project_type)
        evidence.setdefault(project_type, [])

        if reason not in evidence[project_type]:
            evidence[project_type].append(reason)

    # Normalize framework names
    normalized_frameworks = {
        framework.lower() for framework in frameworks
    }

    # 1. Detect API applications
    for framework in API_FRAMEWORKS:
        if framework in normalized_frameworks:
            add_type(
                "api",
                f"Detected API-capable framework: {framework}"
            )

    # 2. Detect frontend / web applications
    for framework in WEB_FRAMEWORKS:
        if framework in normalized_frameworks:
            add_type(
                "web_application",
                f"Detected web framework: {framework}"
            )

    # 3. Detect worker applications
    for relative_path in contents:
        file_path = PurePosixPath(relative_path)
        filename = file_path.name.lower()

        if filename in WORKER_INDICATORS:
            add_type(
                "background_worker",
                f"Detected worker-related file: {relative_path}"
            )

    # 4. Detect CLI applications
    for relative_path in contents:
        file_path = PurePosixPath(relative_path)
        filename = file_path.name.lower()

        if filename in CLI_INDICATORS:
            add_type(
                "cli",
                f"Detected CLI-related file: {relative_path}"
            )

    # 5. Detect Python library projects
    if (
        "pyproject.toml" in {
            PurePosixPath(path).name.lower()
            for path in contents
        }
        or "setup.py" in {
            PurePosixPath(path).name.lower()
            for path in contents
        }
    ):
        if not project_types:
            add_type(
                "library",
                "Detected Python package configuration without "
                "other recognized application indicators"
            )

    return {
        "project_types": sorted(project_types),
        "evidence": evidence,
    }
