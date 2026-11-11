
from app.services.language_detector.detector import detect_languages


def test_python_detection():
    data = {
        "contents": {
            "main.py": "print('hello')",
            "requirements.txt": "fastapi",
        },
        "skipped": {}
    }

    result = detect_languages(data)

    assert "Python" in result["languages"]


def test_multiple_language_detection():
    data = {
        "contents": {
            "main.py": "print('hello')",
            "App.tsx": "export default App",
            "server.go": "package main",
        },
        "skipped": {}
    }

    result = detect_languages(data)

    assert "Python" in result["languages"]
    assert "TypeScript" in result["languages"]
    assert "Go" in result["languages"]


def test_manifest_detection():
    data = {
        "contents": {
            "requirements.txt": "fastapi",
            "Cargo.toml": "[package]",
        },
        "skipped": {}
    }

    result = detect_languages(data)

    assert "Python" in result["languages"]
    assert "Rust" in result["languages"]


def test_unknown_files():
    data = {
        "contents": {
            "README.md": "# Project",
            "config.xyz": "unknown",
        },
        "skipped": {}
    }

    result = detect_languages(data)

    assert result["languages"] == []
    assert len(result["unknown_files"]) == 2


def test_empty_project():
    data = {
        "contents": {},
        "skipped": {}
    }

    result = detect_languages(data)

    assert result["languages"] == []
    assert result["unknown_files"] == []
