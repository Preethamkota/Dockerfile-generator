
import re
import shlex
from dataclasses import dataclass
from typing import Literal

from app.services.environment_analyzer.env_vars import is_secret_name


MAX_DOCKERFILE_CHARS = 20_000
MAX_DOCKERFILE_LINES = 400

INSTRUCTIONS = {
    "FROM", "RUN", "CMD", "LABEL", "EXPOSE", "ENV", "ADD", "COPY",
    "ENTRYPOINT", "VOLUME", "USER", "WORKDIR", "ARG", "ONBUILD",
    "STOPSIGNAL", "HEALTHCHECK", "SHELL",
}

ROOT_USERS = {"root", "0", "0:0", "root:root"}

# Base images must be Docker Official Images or come from these
# publishers. Prevents generated Dockerfiles (e.g. after prompt
# injection through project files) from pulling arbitrary images.
TRUSTED_IMAGE_PREFIXES = (
    "docker.io/library/",
    "library/",
    "gcr.io/distroless/",
    "nginxinc/",
    "oven/",
    "mcr.microsoft.com/",
    "public.ecr.aws/docker/library/",
    "cgr.dev/chainguard/",
)


def is_trusted_image(image: str) -> bool:
    """Official images have no namespace (python:3.12, node:22-slim)."""

    name = image.split("@")[0].lower()

    if "/" not in name:
        return True

    return name.startswith(TRUSTED_IMAGE_PREFIXES)

HEREDOC = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")

FORBIDDEN_RUN_PATTERNS = [
    (re.compile(r"--network[= ]host"), "RUN --network=host is not allowed"),
    (re.compile(r"--security[= ]insecure"), "RUN --security=insecure is not allowed"),
    (re.compile(r"--mount=[^ ]*type=(?:secret|ssh)"), "Secret/SSH mounts are not allowed"),
    (
        re.compile(r"(?:curl|wget)[^|;&]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b"),
        "Piping downloaded scripts into a shell is not allowed",
    ),
    (re.compile(r"\bchmod\s+(?:-R\s+)?0?777\b"), "chmod 777 is not allowed"),
    (re.compile(r"\bsudo\b"), "sudo is not allowed"),
    (re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?\s+/(?:\s|$)"), "Deleting / is not allowed"),
    (re.compile(r"docker\.sock"), "Access to the Docker socket is not allowed"),
]


@dataclass
class LintIssue:
    severity: Literal["error", "warning"]
    line: int
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.message}"


@dataclass
class Instruction:
    keyword: str
    arguments: str
    line: int


def parse_instructions(dockerfile: str) -> list[Instruction]:
    """
    Split a Dockerfile into logical instructions, joining line
    continuations and skipping comments and heredoc bodies.
    """

    instructions = []
    lines = dockerfile.splitlines()
    index = 0

    while index < len(lines):

        start = index
        line = lines[index]
        index += 1

        if not line.strip() or line.lstrip().startswith("#"):
            continue

        parts = [line.rstrip()]

        # Comment lines inside a continuation are skipped by Docker
        # without ending the instruction.
        while parts[-1].endswith("\\") and index < len(lines):
            next_line = lines[index]
            index += 1
            if next_line.lstrip().startswith("#"):
                continue
            parts[-1] = parts[-1][:-1]
            parts.append(next_line.rstrip())

        text = " ".join(part.strip() for part in parts)
        keyword, _, arguments = text.partition(" ")

        heredoc = HEREDOC.search(arguments)

        if heredoc and keyword.upper() in ("RUN", "COPY"):
            terminator = heredoc.group(1)
            while index < len(lines) and lines[index].strip() != terminator:
                index += 1
            index += 1

        instructions.append(
            Instruction(keyword.upper(), arguments.strip(), start + 1)
        )

    return instructions


def _env_pairs(arguments: str) -> list[tuple[str, str]]:
    """Parse ENV/ARG arguments into (name, value) pairs."""

    try:
        tokens = shlex.split(arguments)
    except ValueError:
        tokens = arguments.split()

    if tokens and "=" not in tokens[0]:
        # Legacy form: ENV NAME value
        return [(tokens[0], " ".join(tokens[1:]))]

    return [
        tuple(token.split("=", 1)) if "=" in token else (token, "")
        for token in tokens
    ]


def _copy_sources(arguments: str) -> list[str]:

    tokens = [
        token for token in arguments.split()
        if not token.startswith("--")
    ]

    if tokens and tokens[0].startswith("["):
        try:
            import json
            tokens = json.loads(arguments[arguments.index("["):])
        except ValueError:
            return []

    return tokens[:-1]


def lint_dockerfile(dockerfile: str) -> list[LintIssue]:
    """
    Check Dockerfile structure and security rules.

    Errors make a Dockerfile unacceptable; warnings are reported.
    """

    issues: list[LintIssue] = []

    def error(line, message):
        issues.append(LintIssue("error", line, message))

    def warning(line, message):
        issues.append(LintIssue("warning", line, message))

    if not dockerfile or not dockerfile.strip():
        return [LintIssue("error", 0, "Dockerfile is empty")]

    if len(dockerfile) > MAX_DOCKERFILE_CHARS:
        error(0, f"Dockerfile exceeds {MAX_DOCKERFILE_CHARS} characters")

    if len(dockerfile.splitlines()) > MAX_DOCKERFILE_LINES:
        error(0, f"Dockerfile exceeds {MAX_DOCKERFILE_LINES} lines")

    instructions = parse_instructions(dockerfile)

    if not instructions:
        return [LintIssue("error", 0, "Dockerfile has no instructions")]

    first = next(
        (item for item in instructions if item.keyword != "ARG"), None
    )

    if first is None or first.keyword != "FROM":
        error(instructions[0].line, "The first instruction must be FROM (ARG may precede it)")

    final_user = None
    has_command = False
    stage_count = 0
    stage_names: set[str] = set()

    for item in instructions:

        keyword, arguments, line = item.keyword, item.arguments, item.line

        if keyword not in INSTRUCTIONS:
            error(line, f"Unknown instruction '{keyword}'")
            continue

        if keyword == "FROM":
            stage_count += 1
            final_user = None
            has_command = False

            tokens = [token for token in arguments.split() if not token.startswith("--")]
            image = tokens[0] if tokens else ""

            if len(tokens) >= 3 and tokens[1].upper() == "AS":
                stage_names.add(tokens[2].lower())

            if not image:
                error(line, "FROM requires an image")
            elif image.lower() in stage_names or image.lower() == "scratch":
                pass
            elif "$" in image:
                error(line, "Base image must not be set through a build argument")
            elif not is_trusted_image(image):
                error(line, f"Base image '{image}' is not from a trusted publisher")
            else:
                name = image.split("@")[0]
                tag = name.rsplit(":", 1)[1] if ":" in name.rsplit("/", 1)[-1] else None
                if "@" not in image and tag in (None, "latest"):
                    warning(line, f"Base image '{image}' is not pinned to a version tag")

            if "--platform" in arguments:
                warning(line, "Explicit --platform reduces portability")

        elif keyword == "USER":
            final_user = arguments.strip()

        elif keyword in ("CMD", "ENTRYPOINT"):
            has_command = True

        elif keyword == "RUN":
            for pattern, message in FORBIDDEN_RUN_PATTERNS:
                if pattern.search(arguments):
                    error(line, message)

            if re.search(r"apt-get\s+install(?![^&;]*\s-y)", arguments):
                warning(line, "apt-get install without -y may hang")

        elif keyword == "ADD":
            if re.search(r"\bhttps?://", arguments):
                error(line, "ADD with a remote URL is not allowed; download in RUN with checksum verification")

        elif keyword in ("ENV", "ARG"):
            for name, value in _env_pairs(arguments):
                if is_secret_name(name) and value and not value.startswith("$"):
                    error(line, f"Hardcoded secret in {keyword} {name}")

        elif keyword == "VOLUME" and "docker.sock" in arguments:
            error(line, "Mounting the Docker socket is not allowed")

        if keyword in ("COPY", "ADD") and "--from" not in arguments:
            for source in _copy_sources(arguments):
                if source.startswith("/") or ".." in source.split("/"):
                    error(line, f"COPY source '{source}' is outside the build context")

    if stage_count == 0:
        error(0, "Dockerfile has no FROM instruction")

    if not has_command:
        error(0, "The final stage has no CMD or ENTRYPOINT")

    if final_user is None:
        error(0, "The final stage must switch to a non-root USER")
    elif final_user.split(":")[0] in ROOT_USERS or final_user in ROOT_USERS:
        error(0, "The final stage must not run as root")

    return issues


def lint_errors(dockerfile: str) -> list[str]:
    return [
        str(issue) for issue in lint_dockerfile(dockerfile)
        if issue.severity == "error"
    ]
