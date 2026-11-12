
import re
from pathlib import PurePosixPath

from app.services.environment_analyzer.schema import EnvironmentVariableSpec
from app.utils.redaction import ENV_TEMPLATE_FILENAMES, SECRET_KEYWORDS


NAME = r"([A-Za-z_][A-Za-z0-9_]*)"

# (pattern, has_default group index or None, required when no default)
CODE_PATTERNS = {
    ".py": [
        re.compile(rf"os\.environ\[\s*[\"']{NAME}[\"']\s*\]()"),
        re.compile(rf"os\.environ\.get\(\s*[\"']{NAME}[\"']\s*(,)?"),
        re.compile(rf"os\.getenv\(\s*[\"']{NAME}[\"']\s*(,)?"),
    ],
    ".js": [
        re.compile(rf"process\.env\.{NAME}(\s*(?:\|\||\?\?))?"),
        re.compile(rf"process\.env\[\s*[\"']{NAME}[\"']\s*\](\s*(?:\|\||\?\?))?"),
    ],
    ".java": [
        re.compile(rf"System\.getenv\(\s*\"{NAME}\"\s*\)()"),
    ],
    ".go": [
        re.compile(rf"os\.Getenv\(\s*\"{NAME}\"\s*\)()"),
    ],
}

for extension in (".ts", ".mjs", ".cjs", ".jsx", ".tsx"):
    CODE_PATTERNS[extension] = CODE_PATTERNS[".js"]

CODE_PATTERNS[".kt"] = CODE_PATTERNS[".java"]

# Spring style placeholders: ${DB_URL} or ${DB_URL:default}
PLACEHOLDER = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)(:[^}]*)?\}")
CONFIG_EXTENSIONS = {".properties", ".yml", ".yaml"}

ENV_TEMPLATE_LINE = re.compile(
    r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", re.M
)

SECRET_NAME = re.compile(
    rf"(?:{SECRET_KEYWORDS})|(?:DATABASE|DB|MONGO|REDIS|AMQP|BROKER)_?(?:URL|URI|DSN)$",
    re.IGNORECASE,
)

# Variables set by the container/runtime, not the user.
IGNORED_NAMES = {
    "PATH", "HOME", "HOSTNAME", "PWD", "USER", "SHELL", "TERM",
    "PYTHONPATH", "PYTHONUNBUFFERED", "NODE_PATH",
}


def is_secret_name(name: str) -> bool:
    return SECRET_NAME.search(name) is not None


def _add(
    found: dict,
    name: str,
    has_default: bool,
    source: str,
    path: str,
) -> None:

    if name in IGNORED_NAMES:
        return

    spec = found.setdefault(
        name,
        EnvironmentVariableSpec(
            name=name,
            has_default=has_default,
            is_secret=is_secret_name(name),
        ),
    )

    spec.has_default = spec.has_default or has_default

    if source not in spec.sources:
        spec.sources.append(source)

    if path not in spec.files:
        spec.files.append(path)


def detect_environment_variables(
    files: dict[str, str],
) -> dict[str, EnvironmentVariableSpec]:
    """
    Find environment variable names referenced by code and
    configuration. Values are never recorded.
    """

    found: dict[str, EnvironmentVariableSpec] = {}

    for path, content in files.items():

        name = PurePosixPath(path).name.lower()
        suffix = PurePosixPath(path).suffix.lower()

        for pattern in CODE_PATTERNS.get(suffix, []):
            for match in pattern.finditer(content):
                _add(found, match.group(1), bool(match.group(2)), "source_code", path)

        if suffix in CONFIG_EXTENSIONS:
            for match in PLACEHOLDER.finditer(content):
                _add(found, match.group(1), bool(match.group(2)), "configuration", path)

        if name in ENV_TEMPLATE_FILENAMES:
            for match in ENV_TEMPLATE_LINE.finditer(content):
                _add(found, match.group(1), False, "configuration", path)

    for spec in found.values():
        spec.required = not spec.has_default

    return found


def merge_llm_environment_variables(
    found: dict[str, EnvironmentVariableSpec],
    llm_variables: list[dict],
) -> list[EnvironmentVariableSpec]:
    """
    Merge LLM findings: deterministic flags win, the LLM adds purpose,
    secret classification and variables not found by patterns.
    """

    for item in llm_variables or []:

        if not isinstance(item, dict) or not item.get("name"):
            continue

        name = item["name"]

        if name in IGNORED_NAMES:
            continue

        spec = found.get(name)

        if spec is None:
            spec = EnvironmentVariableSpec(
                name=name,
                required=bool(item.get("required")),
                has_default=bool(item.get("has_default")),
                is_secret=bool(item.get("is_secret")) or is_secret_name(name),
            )
            found[name] = spec

        else:
            spec.is_secret = spec.is_secret or bool(item.get("is_secret"))

        spec.purpose = spec.purpose or item.get("purpose")

        if "llm" not in spec.sources:
            spec.sources.append("llm")

    return sorted(found.values(), key=lambda spec: spec.name)
