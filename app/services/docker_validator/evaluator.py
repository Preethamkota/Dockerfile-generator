
import re
from dataclasses import asdict, dataclass, field

from app.utils.redaction import redact_secrets


MAX_EXCERPT_CHARS = 6000
MAX_SUMMARY_CHARS = 400
CONTEXT_LINES = 8

BUILDKIT_PREFIX = re.compile(r"^#\d+ (?:\d+\.\d+ )?")


@dataclass
class ErrorAnalysis:
    category: str
    summary: str
    excerpt: str
    # Whether regenerating the Dockerfile could plausibly help.
    retryable: bool
    # Known fixes for recognised failures, given to the repair LLM.
    hints: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# (category, retryable, patterns). Checked in order; first match wins.
CATEGORIES = [
    ("docker_unavailable", False, [
        r"Cannot connect to the Docker daemon",
        r"docker: command not found",
        r"Docker CLI is not installed",
        r"permission denied while trying to connect to the Docker daemon",
    ]),
    ("disk_space", False, [r"no space left on device"]),
    ("timeout", False, [r"\[command timed out after \d+ seconds\]"]),
    ("dockerfile_syntax", True, [
        r"dockerfile parse error", r"unknown instruction",
        r"failed to parse", r"Syntax error",
    ]),
    ("base_image", True, [
        r"pull access denied", r"manifest unknown",
        r"failed to resolve source metadata", r"repository does not exist",
        r"manifest for .* not found",
    ]),
    ("missing_file", True, [
        r"Could not open requirements file",
        r"failed to compute cache key", r"failed to calculate checksum",
        r"\"/[^\"]+\": not found", r"COPY failed",
    ]),
    ("network", True, [
        r"Temporary failure in name resolution", r"Could not resolve host",
        r"getaddrinfo (?:ENOTFOUND|EAI_AGAIN)", r"TLS handshake timeout",
        r"i/o timeout", r"Connection timed out", r"Network is unreachable",
    ]),
    ("toolchain_mismatch", True, [
        r"Unsupported class file major version",
        r"AsmReferenceResolver",
        r"has been compiled by a more recent version of the Java Runtime",
        r"invalid target release",
    ]),
    ("dependency_install", True, [
        r"poetry\.lock was last generated", r"Run `poetry lock`",
        r"gyp ERR!",
        r"No matching distribution found", r"Could not find a version",
        r"ResolutionImpossible", r"subprocess-exited-with-error",
        r"pg_config executable not found", r"npm ERR!", r"npm error",
        r"ERESOLVE", r"ETARGET", r"ERR_PNPM", r"error An unexpected error occurred",
        r"Could not resolve dependencies", r"Could not resolve all",
        r"lockfile .* (?:outdated|needs to be updated)", r"frozen-lockfile",
        r"go: .*: (?:reading|verifying|unknown revision)",
    ]),
    ("compilation", True, [
        r"COMPILATION ERROR", r"BUILD FAILURE", r"error TS\d+",
        r"cannot find symbol", r"SyntaxError", r"Compilation failed",
        r"\.go:\d+:\d+: ", r"FAILURE: Build failed",
    ]),
    ("command_not_found", True, [
        r"command not found", r"executable file not found",
        r"exit code: 127", r"not found in \$PATH",
    ]),
    ("permission", True, [r"Permission denied", r"EACCES"]),
]

# Well-known failures and their usual fix, added to the repair prompt.
KNOWN_FIXES = [
    (r"poetry\.lock was last generated|Run `poetry lock`",
     "poetry.lock is out of date with pyproject.toml: regenerate it in the build "
     "(poetry lock) before poetry install."),
    (r"Could not open requirements file",
     "A requirements file includes another file (-r) that was not copied yet: "
     "copy the referenced requirements files (or the project) before pip install."),
    (r"pg_config executable not found|libpq-fe\.h",
     "psycopg2 needs libpq-dev and gcc installed before pip install, "
     "or use psycopg2-binary."),
    (r"Failed to build .*psycopg2|psycopg2.*failed-wheel",
     "psycopg2 failed to compile: this psycopg2 version may not support the Python "
     "version; use a Python version it supports or a newer psycopg2/psycopg2-binary."),
    (r"gyp ERR!|node-gyp",
     "A native npm module is compiled with node-gyp: install python3, make and g++ "
     "in the build stage before installing dependencies."),
    (r"Unsupported class file major version|AsmReferenceResolver",
     "The JDK is newer than the Gradle wrapper version supports: use a JDK image the "
     "wrapper's Gradle version supports, or build with a newer Gradle."),
    (r"frozen-lockfile|lockfile needs to be updated|npm ci` can only install|npm ci can only install",
     "The lock file is out of sync with package.json: install without the frozen "
     "lockfile / ci mode (npm install, yarn install)."),
    (r"No matching distribution found|Could not find a version that satisfies",
     "A pinned package version is not available for this Python version: check the "
     "base image Python version against the project's requirements."),
    (r"no main manifest attribute|Unable to access jarfile",
     "The copied JAR is not executable: copy the Spring Boot repackaged JAR "
     "(the one containing BOOT-INF/)."),
    (r"Testcontainers|Could not find a valid Docker environment",
     "The build needs a Docker daemon (Testcontainers), which the build sandbox does "
     "not provide: skip the step or profile that needs it if the project allows."),
    (r"ModuleNotFoundError|No module named",
     "A Python module is missing at runtime: check that dependencies are installed "
     "and that the start command runs from the directory containing the package."),
]


def known_fixes(output: str) -> list[str]:
    return [
        hint for pattern, hint in KNOWN_FIXES
        if re.search(pattern, output, re.IGNORECASE)
    ]


ERROR_LINE = re.compile(
    r"error|failed|not found|denied|cannot|could not|exception|fatal",
    re.IGNORECASE,
)

# Container start-up failures caused by the image, not the environment.
FIXABLE_RUNTIME_PATTERNS = [
    r"ModuleNotFoundError", r"No module named", r"ImportError",
    r"command not found", r"executable file not found",
    r"no such file or directory", r"Cannot find module",
    r"ERR_MODULE_NOT_FOUND", r"Unable to access jarfile",
    r"ClassNotFoundException", r"no main manifest attribute",
    r"exec format error", r"Permission denied", r"EACCES",
    r"Could not locate a Flask application", r"Error loading ASGI app",
    r"Attribute \".*\" not found",
]


def _clean(line: str) -> str:
    return BUILDKIT_PREFIX.sub("", line.rstrip())


def extract_excerpt(output: str) -> str:
    """Error-relevant lines plus the end of the log, secrets redacted."""

    lines = [_clean(line) for line in output.splitlines()]
    selected: set[int] = set()

    error_indexes = [
        index for index, line in enumerate(lines) if ERROR_LINE.search(line)
    ]

    for index in error_indexes[-6:]:
        selected.update(range(max(0, index - CONTEXT_LINES), min(len(lines), index + 3)))

    selected.update(range(max(0, len(lines) - 25), len(lines)))

    excerpt_lines = []
    previous = None

    for index in sorted(selected):
        if previous is not None and index != previous + 1:
            excerpt_lines.append("...")
        excerpt_lines.append(lines[index])
        previous = index

    excerpt = "\n".join(excerpt_lines)

    if len(excerpt) > MAX_EXCERPT_CHARS:
        excerpt = "...\n" + excerpt[-MAX_EXCERPT_CHARS:]

    return redact_secrets(excerpt)


def _summary(output: str, pattern: str | None) -> str:

    lines = [_clean(line) for line in output.splitlines() if line.strip()]

    if pattern:
        for line in reversed(lines):
            if re.search(pattern, line, re.IGNORECASE):
                return redact_secrets(line.strip())[:MAX_SUMMARY_CHARS]

    for line in reversed(lines):
        if ERROR_LINE.search(line):
            return redact_secrets(line.strip())[:MAX_SUMMARY_CHARS]

    return "Build failed without a recognizable error message"


def analyze_build_failure(output: str) -> ErrorAnalysis:
    """Classify a failed build and extract the useful part of its log."""

    for category, retryable, patterns in CATEGORIES:
        for pattern in patterns:
            if re.search(pattern, output, re.IGNORECASE):
                return ErrorAnalysis(
                    category=category,
                    summary=_summary(output, pattern),
                    excerpt=extract_excerpt(output),
                    retryable=retryable,
                    hints=known_fixes(output),
                )

    return ErrorAnalysis(
        category="unknown",
        summary=_summary(output, None),
        excerpt=extract_excerpt(output),
        retryable=True,
        hints=known_fixes(output),
    )


def is_fixable_runtime_failure(logs: str) -> bool:
    return any(
        re.search(pattern, logs, re.IGNORECASE)
        for pattern in FIXABLE_RUNTIME_PATTERNS
    )


def validate_image(image: dict | None, expected_port: int | None) -> dict:
    """Check the built image configuration."""

    if image is None:
        return {"valid": False, "errors": ["Built image could not be inspected"], "warnings": []}

    config = image.get("Config") or {}
    errors, warnings = [], []

    user = (config.get("User") or "").strip()

    if not user or user.split(":")[0] in ("root", "0"):
        errors.append("Image runs as root")

    if not config.get("Cmd") and not config.get("Entrypoint"):
        errors.append("Image has no CMD or ENTRYPOINT")

    exposed = set((config.get("ExposedPorts") or {}).keys())

    if expected_port and f"{expected_port}/tcp" not in exposed:
        warnings.append(f"Port {expected_port} is not exposed")

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "user": user,
        "exposed_ports": sorted(exposed),
        "size_bytes": image.get("Size"),
    }
