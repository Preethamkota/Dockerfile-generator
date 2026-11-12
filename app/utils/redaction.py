
import re
from pathlib import PurePosixPath


REDACTED = "<redacted>"


# Files whose contents must never leave the host.
SENSITIVE_FILENAMES = {
    ".npmrc", ".pypirc", ".netrc", ".git-credentials",
    ".htpasswd", "credentials", "credentials.json",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
    "terraform.tfstate", "terraform.tfstate.backup",
}

SENSITIVE_EXTENSIONS = {
    ".pem", ".key", ".p12", ".pfx", ".jks",
    ".keystore", ".tfstate", ".kdbx",
}

SENSITIVE_NAME_PREFIXES = (
    "secrets.", "secret.", "service-account", "serviceaccount",
)

# Environment templates are useful (variable names, defaults); secret
# values inside them are redacted like any other configuration file.
ENV_TEMPLATE_FILENAMES = {
    ".env.example", ".env.sample", ".env.template", ".env.dist",
}

CONFIG_EXTENSIONS = {
    ".yml", ".yaml", ".properties", ".ini", ".cfg",
    ".toml", ".conf", ".env",
}

SECRET_KEYWORDS = (
    r"password|passwd|pwd|secret|token|api[_-]?key|apikey|"
    r"private[_-]?key|access[_-]?key|client[_-]?secret|"
    r"credentials?|auth[_-]?key|signing[_-]?key"
)

SECRET_KEY = rf"[A-Za-z0-9_.\-]*(?:{SECRET_KEYWORDS})[A-Za-z0-9_.\-]*"

PRIVATE_KEY_BLOCK = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r".*?"
    r"-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)

TOKEN_PATTERNS = [
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    re.compile(
        r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
        r"\.[A-Za-z0-9_\-]{10,}\b"
    ),
]

# scheme://user:password@host
URL_CREDENTIALS = re.compile(
    r"(?P<prefix>\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s:/@]+:)"
    r"(?P<value>[^\s@/]+)"
    r"(?P<suffix>@)"
)

# password = "literal" / "apiKey": "literal"
QUOTED_ASSIGNMENT = re.compile(
    rf"(?P<prefix>\b{SECRET_KEY}[\"']?\s*[:=]\s*)"
    r"(?P<quote>[\"'])(?P<value>[^\"'\n]{4,})(?P=quote)",
    re.IGNORECASE,
)

# password: value / password=value in configuration files
CONFIG_ASSIGNMENT = re.compile(
    rf"^(?P<prefix>\s*[\"']?{SECRET_KEY}[\"']?\s*[:=]\s*)"
    r"(?P<value>[^\s#].*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)

# Values that reference the environment rather than contain a secret.
REFERENCE_PREFIXES = ("$", "%(", "{{", "<", "process.env", "os.environ")
PLACEHOLDER_VALUES = {"", "none", "null", "true", "false", "changeme"}

# Dependency version specifiers, e.g. "^9.0.0", "~1.2", ">=2.0", "latest".
VERSION_SPECIFIER = re.compile(
    r"^(?:[\^~<>=!*]{0,3}\s*v?\d+(?:\.[\dxX*]+)*"
    r"(?:[-+.][0-9A-Za-z.\-]+)?|\*|latest|next)$"
)


def is_sensitive_file(relative_path: str) -> bool:
    """Return True for files whose contents must never be shared."""

    name = PurePosixPath(relative_path).name.lower()

    if name in ENV_TEMPLATE_FILENAMES:
        return False

    if name == ".env" or name.startswith(".env."):
        return True

    if name in SENSITIVE_FILENAMES:
        return True

    if PurePosixPath(name).suffix in SENSITIVE_EXTENSIONS:
        return True

    return name.startswith(SENSITIVE_NAME_PREFIXES)


def _is_safe_value(value: str) -> bool:
    """Values that reference the environment or are not secrets."""

    stripped = value.strip().strip("\"'")

    return (
        stripped.lower() in PLACEHOLDER_VALUES
        or VERSION_SPECIFIER.match(stripped) is not None
        or stripped.startswith(REFERENCE_PREFIXES)
        or "getenv" in stripped
        or "environ" in stripped
    )


def _redact_value(match: re.Match) -> str:
    value = match.group("value")

    if _is_safe_value(value):
        return match.group(0)

    groups = match.groupdict()

    quote = groups.get("quote") or ""
    suffix = groups.get("suffix") or ""

    return f"{match.group('prefix')}{quote}{REDACTED}{quote}{suffix}"


def redact_secrets(content: str, relative_path: str = "") -> str:
    """
    Remove likely secret values from text while keeping its structure.

    Variable names are preserved so that the LLM can still identify
    required environment variables.
    """

    name = PurePosixPath(relative_path).name.lower()
    suffix = PurePosixPath(name).suffix

    content = PRIVATE_KEY_BLOCK.sub(f"{REDACTED} private key", content)

    for pattern in TOKEN_PATTERNS:
        content = pattern.sub(REDACTED, content)

    content = URL_CREDENTIALS.sub(_redact_value, content)
    content = QUOTED_ASSIGNMENT.sub(_redact_value, content)

    if name in ENV_TEMPLATE_FILENAMES or suffix in CONFIG_EXTENSIONS:
        content = CONFIG_ASSIGNMENT.sub(_redact_value, content)

    return content
