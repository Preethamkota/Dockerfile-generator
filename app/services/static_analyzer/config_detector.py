
from pathlib import PurePosixPath


CONFIGURATION_RULES = {
    # Environment configuration
    ".env": "environment",
    ".env.example": "environment",
    ".env.sample": "environment",
    ".env.template": "environment",
    ".flaskenv": "environment",

    # Application configuration
    "config.py": "application",
    "settings.py": "application",
    "settings.toml": "application",
    "config.yaml": "application",
    "config.yml": "application",
    "config.json": "application",
    "application.properties": "application",
    "application.yml": "application",
    "application.yaml": "application",

    # Build configuration
    "pyproject.toml": "build",
    "setup.cfg": "build",
    "tsconfig.json": "build",
    "webpack.config.js": "build",
    "webpack.config.ts": "build",
    "vite.config.js": "build",
    "vite.config.ts": "build",
    "vite.config.mjs": "build",
    "vite.config.mts": "build",

    # Tool configuration
    "pytest.ini": "tool",
    "tox.ini": "tool",
    "mypy.ini": "tool",
    ".eslintrc": "tool",
    ".prettierrc": "tool",
    ".babelrc": "tool",
    "ruff.toml": "tool",
}


def detect_configurations(extractor_output: dict) -> dict:
    """
    Detect configuration files using filename-based rules.

    Only file paths are inspected. Configuration contents,
    including environment variable values, are not returned.
    """

    contents = extractor_output.get("contents", {})

    configurations = {
        "environment": [],
        "application": [],
        "build": [],
        "tool": [],
    }

    for relative_path in contents:

        file_path = PurePosixPath(relative_path)
        filename = file_path.name.lower()

        category = CONFIGURATION_RULES.get(filename)

        if category is None:
            continue

        configurations[category].append(relative_path)

    # Sort results for deterministic output
    for category in configurations:
        configurations[category].sort()

    return {
        "configuration_files": configurations
    }
