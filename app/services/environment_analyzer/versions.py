
import json
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath

from app.services.environment_analyzer.schema import (
    ResolvedValue,
    resolved,
    unknown,
)


# Documented defaults when a project does not declare a version.
DEFAULT_VERSIONS = {
    "python": "3.12",
    "node": "22",
    "java": "21",
    "go": "1.23",
}

# Versions with maintained official images; others are clamped.
SUPPORTED_PYTHON = ["3.9", "3.10", "3.11", "3.12", "3.13"]
SUPPORTED_NODE = ["18", "20", "22", "24"]
SUPPORTED_JAVA = ["8", "11", "17", "21", "25"]


def _files_named(contents: dict, app_root: str, name: str) -> list[str]:
    """Files with the given name in app_root, then anywhere."""

    matches = [
        path for path in contents
        if PurePosixPath(path).name.lower() == name.lower()
    ]

    root_matches = [
        path for path in matches
        if str(PurePosixPath(path).parent) == app_root
    ]

    return root_matches + [path for path in matches if path not in root_matches]


def _pick_version(
    constraint: str,
    supported: list[str],
    preferred: str | None = None,
) -> str | None:
    """
    Choose a supported version satisfying a simple constraint.

    Handles exact versions (3.11, 3.11.4, ==3.11, 20.x), lower bounds
    (>=3.10, ^20, ~20.1) and upper bounds (<3.13, <=21). For ranges the
    preferred (default) version is used when it satisfies the
    constraint, otherwise the newest satisfying version: open ranges
    such as ^3.8 should not select a release newer than the project's
    pinned dependencies support. Returns None if the constraint cannot
    be interpreted.
    """

    width = len(supported[0].split("."))

    def key(version: str) -> tuple[int, ...]:
        parts = [int(part) for part in version.split(".")[:width]]
        return tuple(parts + [0] * (width - len(parts)))

    lower = upper = exact = None
    upper_inclusive = False

    for part in re.split(r"[,\s|&]+", constraint.strip()):

        match = re.match(
            r"^(>=|<=|>|<|==|~=|\^|~|=)?v?(\d+(?:\.\d+)*)", part
        )

        if not match:
            continue

        operator, number = match.groups()

        if operator in (None, "==", "="):
            exact = key(number)
        elif operator in (">=", ">"):
            lower = key(number)
        elif operator in ("^", "~", "~="):
            # ^1.2 -> <2 ; ~=3.11 -> <4 ; ~3.11 -> <3.12
            lower = key(number)
            major = lower[0]
            if operator == "~" and width > 1 and number.count(".") >= 1:
                upper = (major, lower[1] + 1)
            else:
                upper = (major + 1,) + (0,) * (width - 1)
        elif operator == "<":
            upper = key(number)
        else:
            upper, upper_inclusive = key(number), True

    if exact is not None:
        for version in supported:
            if key(version) == exact:
                return version

        newer = [v for v in supported if key(v) > exact]
        # Unsupported exact version: closest newer, else newest.
        return min(newer, key=key) if newer else max(supported, key=key)

    if lower is None and upper is None:
        return None

    candidates = [
        version for version in supported
        if (lower is None or key(version) >= lower)
        and (
            upper is None
            or key(version) < upper
            or (upper_inclusive and key(version) == upper)
        )
    ]

    if preferred in candidates:
        return preferred

    return max(candidates, key=key) if candidates else None


def detect_python_version(contents: dict, app_root: str) -> ResolvedValue:

    for path in _files_named(contents, app_root, ".python-version"):
        line = contents[path].strip().splitlines()[0:1]
        if line:
            version = _pick_version(line[0], SUPPORTED_PYTHON, DEFAULT_VERSIONS["python"])
            if version:
                return resolved(version, "configuration", f"{path}: {line[0]}")

    for path in _files_named(contents, app_root, "runtime.txt"):
        match = re.search(r"python-(\d+\.\d+)", contents[path])
        if match:
            version = _pick_version(match.group(1), SUPPORTED_PYTHON, DEFAULT_VERSIONS["python"])
            if version:
                return resolved(version, "configuration", f"{path}: {match.group(0)}")

    for path in _files_named(contents, app_root, "pyproject.toml"):
        try:
            data = tomllib.loads(contents[path])
        except tomllib.TOMLDecodeError:
            continue

        constraint = data.get("project", {}).get("requires-python")
        constraint = constraint or (
            data.get("tool", {}).get("poetry", {})
            .get("dependencies", {}).get("python")
        )

        if isinstance(constraint, str):
            version = _pick_version(constraint, SUPPORTED_PYTHON, DEFAULT_VERSIONS["python"])
            if version:
                return resolved(
                    version, "configuration",
                    f"{path}: requires-python {constraint}",
                )

    for path in _files_named(contents, app_root, "Pipfile"):
        match = re.search(
            r'python_version\s*=\s*["\'](\d+\.\d+)', contents[path]
        )
        if match:
            version = _pick_version(match.group(1), SUPPORTED_PYTHON, DEFAULT_VERSIONS["python"])
            if version:
                return resolved(version, "configuration", f"{path}: {match.group(0)}")

    return unknown()


def detect_node_version(contents: dict, app_root: str) -> ResolvedValue:

    for name in (".nvmrc", ".node-version"):
        for path in _files_named(contents, app_root, name):
            text = contents[path].strip()
            if text:
                version = _pick_version(text.splitlines()[0], SUPPORTED_NODE, DEFAULT_VERSIONS["node"])
                if version:
                    return resolved(version, "configuration", f"{path}: {text}")

    for path in _files_named(contents, app_root, "package.json"):
        try:
            data = json.loads(contents[path])
        except json.JSONDecodeError:
            continue

        engines = data.get("engines") if isinstance(data, dict) else None
        constraint = engines.get("node") if isinstance(engines, dict) else None

        if isinstance(constraint, str):
            version = _pick_version(constraint, SUPPORTED_NODE, DEFAULT_VERSIONS["node"])
            if version:
                return resolved(
                    version, "configuration",
                    f"{path}: engines.node {constraint}",
                )

    return unknown()


def detect_java_version(contents: dict, app_root: str) -> ResolvedValue:

    for path in _files_named(contents, app_root, "pom.xml"):
        try:
            root = ET.fromstring(contents[path])
        except ET.ParseError:
            continue

        for tag in (
            "java.version",
            "maven.compiler.release",
            "maven.compiler.target",
            "maven.compiler.source",
        ):
            value = root.findtext(f".//{{*}}properties/{{*}}{tag}")
            if value and value.strip():
                raw = value.strip().removeprefix("1.")
                version = _pick_version(raw, SUPPORTED_JAVA, DEFAULT_VERSIONS["java"])
                if version:
                    return resolved(version, "configuration", f"{path}: {tag}={value.strip()}")

    patterns = [
        r"JavaLanguageVersion\.of\(\s*(\d+)\s*\)",
        r"JavaVersion\.VERSION_(?:1_)?(\d+)",
        r"(?:source|target)Compatibility\s*=\s*['\"]?(?:1\.)?(\d+)",
        r"jvmToolchain\(\s*(\d+)\s*\)",
    ]

    for name in ("build.gradle", "build.gradle.kts"):
        for path in _files_named(contents, app_root, name):
            for pattern in patterns:
                match = re.search(pattern, contents[path])
                if match:
                    version = _pick_version(match.group(1), SUPPORTED_JAVA, DEFAULT_VERSIONS["java"])
                    if version:
                        return resolved(version, "configuration", f"{path}: {match.group(0)}")

    return unknown()


def detect_go_version(contents: dict, app_root: str) -> ResolvedValue:

    for path in _files_named(contents, app_root, "go.mod"):
        match = re.search(r"^go\s+(\d+\.\d+)", contents[path], re.MULTILINE)
        if match:
            return resolved(match.group(1), "configuration", f"{path}: {match.group(0)}")

    return unknown()


VERSION_DETECTORS = {
    "python": detect_python_version,
    "node": detect_node_version,
    "java": detect_java_version,
    "go": detect_go_version,
}


def detect_runtime_version(
    runtime: str,
    contents: dict,
    app_root: str,
    llm_version: str | None = None,
) -> ResolvedValue:
    """
    Resolve the runtime version: project files, then LLM, then default.
    """

    detector = VERSION_DETECTORS.get(runtime)

    if detector:
        result = detector(contents, app_root)
        if result.is_known:
            return result

    supported = {
        "python": SUPPORTED_PYTHON,
        "node": SUPPORTED_NODE,
        "java": SUPPORTED_JAVA,
    }.get(runtime)

    if llm_version and supported:
        version = _pick_version(str(llm_version), supported, DEFAULT_VERSIONS.get(runtime))
        if version:
            return resolved(version, "llm", f"LLM analysis: {llm_version}")

    if runtime in DEFAULT_VERSIONS:
        return resolved(
            DEFAULT_VERSIONS[runtime],
            "default",
            "No version declared; using documented default",
        )

    return unknown()
