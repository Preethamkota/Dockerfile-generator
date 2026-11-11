
from pathlib import PurePosixPath


ENTRYPOINT_RULES = {
    "python": {
        "main.py": ("high", "Common Python application entry point"),
        "app.py": ("high", "Common Python application entry point"),
        "asgi.py": ("medium", "ASGI application entry point"),
        "wsgi.py": ("medium", "WSGI application entry point"),
    },
    "javascript": {
        "server.js": ("high", "Common JavaScript server entry point"),
        "index.js": ("high", "Common JavaScript entry point"),
        "app.js": ("high", "Common JavaScript application entry point"),
        "main.js": ("high", "Common JavaScript entry point"),
    },
    "typescript": {
        "server.ts": ("high", "Common TypeScript server entry point"),
        "index.ts": ("high", "Common TypeScript entry point"),
        "app.ts": ("high", "Common TypeScript application entry point"),
        "main.ts": ("high", "Common TypeScript entry point"),
    },
}

IGNORED_PATH_PARTS = {
    "tests",
    "test",
    "examples",
    "node_modules",
    "dist",
    "build",
}


def _detect_language(file_path: PurePosixPath) -> str | None:
    extension = file_path.suffix.lower()

    extension_map = {
        ".py": "python",
        ".js": "javascript",
        ".mjs": "javascript",
        ".cjs": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
    }

    if extension == ".java":
        return "java"

    return extension_map.get(extension)


def _get_candidate(file_path: PurePosixPath) -> dict | None:
    language = _detect_language(file_path)

    if language is None:
        return None

    filename = file_path.name.lower()

    # Java entry-point naming conventions
    if language == "java":
        if filename.endswith("application.java"):
            return {
                "language": "java",
                "confidence": "high",
                "reason": "Java application class naming convention",
            }

        if filename.endswith("main.java"):
            return {
                "language": "java",
                "confidence": "medium",
                "reason": "Java main class naming convention",
            }

        return None

    # Python, JavaScript and TypeScript rules
    rule = ENTRYPOINT_RULES.get(language, {}).get(filename)

    if rule is None:
        return None

    confidence, reason = rule

    return {
        "language": language,
        "confidence": confidence,
        "reason": reason,
    }


def detect_entrypoints(extractor_output: dict) -> dict:
    """
    Detect likely application entry points from extracted files.

    Args:
        extractor_output: Output from Content Extractor.

    Returns:
        Dictionary containing entry-point candidates.
    """

    contents = extractor_output.get("contents", {})

    entrypoints = []

    for relative_path in contents:

        file_path = PurePosixPath(relative_path)

        # Ignore test, example and generated directories
        if any(
            part.lower() in IGNORED_PATH_PARTS
            for part in file_path.parts
        ):
            continue

        candidate = _get_candidate(file_path)

        if candidate is None:
            continue

        entrypoints.append({
            "file": relative_path,
            **candidate,
        })

    # Prioritize high-confidence candidates
    confidence_order = {
        "high": 0,
        "medium": 1,
        "low": 2,
    }

    entrypoints.sort(
        key=lambda item: (
            confidence_order[item["confidence"]],
            item["file"],
        )
    )

    return {
        "entrypoints": entrypoints
    }
