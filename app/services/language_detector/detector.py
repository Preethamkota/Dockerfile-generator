
from pathlib import PurePosixPath


# Source file extension -> programming language
EXTENSION_MAP = {
    ".py": "Python",
    ".pyi": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".c": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".h": "C/C++",
    ".hpp": "C++",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".scala": "Scala",
    ".r": "R",
    ".dart": "Dart",
    ".lua": "Lua",
    ".sh": "Shell",
    ".sql": "SQL",
}


# Dependency/configuration files -> language ecosystem
MANIFEST_MAP = {
    "requirements.txt": "Python",
    "pyproject.toml": "Python",
    "setup.py": "Python",
    "setup.cfg": "Python",
    "pipfile": "Python",
    "cargo.toml": "Rust",
    "go.mod": "Go",
    "gemfile": "Ruby",
    "composer.json": "PHP",
    "pom.xml": "Java",
    "build.gradle": "Java",
    "build.gradle.kts": "Kotlin",
    "package.json": "JavaScript",
}


def detect_languages(extractor_output: dict) -> dict:
    """
    Detect programming languages using extracted file paths.

    Args:
        extractor_output: Output returned by extract_file_contents().

    Returns:
        Dictionary containing detected languages and evidence.
    """

    contents = extractor_output.get("contents", {})

    detected_languages = {}
    unknown_files = []

    for relative_path in contents.keys():

        path = PurePosixPath(relative_path)
        filename = path.name.lower()
        extension = path.suffix.lower()

        language = EXTENSION_MAP.get(extension)
        evidence_type = "extension"

        # Check dependency/configuration filenames
        if filename in MANIFEST_MAP:
            manifest_language = MANIFEST_MAP[filename]

            if manifest_language not in detected_languages:
                detected_languages[manifest_language] = []

            detected_languages[manifest_language].append({
                "file": relative_path,
                "type": "manifest"
            })

        if language:
            if language not in detected_languages:
                detected_languages[language] = []

            detected_languages[language].append({
                "file": relative_path,
                "type": evidence_type
            })

        elif filename not in MANIFEST_MAP:
            unknown_files.append(relative_path)

    return {
        "languages": list(detected_languages.keys()),
        "evidence": detected_languages,
        "unknown_files": unknown_files,
        "skipped_files": extractor_output.get("skipped", {})
    }
