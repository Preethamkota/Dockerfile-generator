
from pathlib import PurePosixPath


DOCKERFILE_NAMES = {
    "dockerfile",
}

COMPOSE_FILENAMES = {
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
}

DOCKERIGNORE_NAMES = {
    ".dockerignore",
}

DOCKER_BUILD_CONFIG_NAMES = {
    "docker-bake.hcl",
    "docker-bake.json",
}


def detect_docker_files(extractor_output: dict) -> dict:
    """
    Detect existing Docker-related files in a project.

    Only file paths are inspected. File contents are not returned.
    """

    contents = extractor_output.get("contents", {})

    result = {
        "dockerfiles": [],
        "compose_files": [],
        "dockerignore_files": [],
        "build_config_files": [],
    }

    for relative_path in contents:

        file_path = PurePosixPath(relative_path)
        filename = file_path.name.lower()

        # Dockerfile and variants:
        # Dockerfile, Dockerfile.dev, Dockerfile.prod
        if (
            filename == "dockerfile"
            or filename.startswith("dockerfile.")
        ):
            result["dockerfiles"].append(relative_path)

        elif filename in COMPOSE_FILENAMES:
            result["compose_files"].append(relative_path)

        elif filename in DOCKERIGNORE_NAMES:
            result["dockerignore_files"].append(relative_path)

        elif filename in DOCKER_BUILD_CONFIG_NAMES:
            result["build_config_files"].append(relative_path)

    # Ensure deterministic output
    for category in result:
        result[category].sort()

    result["has_docker_configuration"] = any(
        result[category]
        for category in result
        if category != "has_docker_configuration"
    )

    return result
