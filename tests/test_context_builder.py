
from app.services.llm_analyzer.context_builder import (
    build_llm_context
)


def test_context_builder():

    static_analysis = {
        "project_types": ["backend"],
        "entrypoints": ["src/server.js"],
        "build_tools": ["npm"]
    }

    file_contents = {
        "package.json": '{"name": "my-api"}',
        "src/server.js": "const express = require('express')"
    }

    result = build_llm_context(
        static_analysis,
        file_contents
    )

    assert result["static_analysis"] == static_analysis

    assert "package.json" in result["source_files"]

    assert "src/server.js" in result["source_files"]


def test_large_file_truncation():

    static_analysis = {}

    file_contents = {
        "large.py": "a" * 20000
    }

    result = build_llm_context(
        static_analysis,
        file_contents
    )

    content = result["source_files"]["large.py"]

    assert len(content) < 20000
    assert "[FILE TRUNCATED]" in content


def test_non_string_content_is_skipped():

    result = build_llm_context(
        {},
        {
            "valid.py": "print('hello')",
            "invalid.py": None
        }
    )

    assert "valid.py" in result["source_files"]
    assert "invalid.py" not in result["source_files"]


from app.services.llm_analyzer.context_builder import (
    MAX_FILE_CHARS,
    TRUNCATION_MARKER,
)


def test_file_at_limit_is_not_truncated():

    result = build_llm_context(
        {},
        {"exact.py": "a" * MAX_FILE_CHARS}
    )

    assert result["source_files"]["exact.py"] == "a" * MAX_FILE_CHARS
    assert result["context_summary"]["truncated_files"] == []


def test_truncated_file_keeps_first_12000_characters():

    content = "a" * MAX_FILE_CHARS + "b" * 5000

    result = build_llm_context({}, {"large.py": content})

    truncated = result["source_files"]["large.py"]

    assert truncated == "a" * MAX_FILE_CHARS + TRUNCATION_MARKER
    assert "large.py" in result["context_summary"]["truncated_files"]


def test_empty_file_contents():

    result = build_llm_context({"project_types": []}, {})

    assert result["source_files"] == {}
    assert result["context_summary"]["included_files"] == 0
    assert result["context_summary"]["total_chars"] == 0


def test_project_metadata_is_included():

    metadata = {"languages": ["Python"], "frameworks": ["FastAPI"]}

    result = build_llm_context({}, {"main.py": ""}, metadata)

    assert result["project_metadata"] == metadata


def test_total_budget_prioritizes_manifests_and_entrypoints():

    file_contents = {
        "tests/test_app.py": "t" * 5000,
        "src/utils.py": "u" * 5000,
        "main.py": "m" * 5000,
        "requirements.txt": "fastapi",
    }

    result = build_llm_context(
        {},
        file_contents,
        max_total_chars=9000,
    )

    source_files = result["source_files"]
    summary = result["context_summary"]

    assert source_files["requirements.txt"] == "fastapi"
    assert source_files["main.py"] == "m" * 5000
    # Partially included: remaining budget is above the minimum
    assert source_files["src/utils.py"].endswith(TRUNCATION_MARKER)
    # Lowest priority file no longer fits
    assert "tests/test_app.py" not in source_files
    assert (
        summary["omitted_files"]["tests/test_app.py"]
        == "context budget exceeded"
    )
    assert summary["total_chars"] <= 9000


def test_total_budget_is_never_exceeded():

    file_contents = {
        f"module_{index}.py": "x" * 9000
        for index in range(20)
    }

    result = build_llm_context({}, file_contents)

    total = sum(len(content) for content in result["source_files"].values())

    assert total <= 48000
    assert result["context_summary"]["total_chars"] == total
    assert result["context_summary"]["omitted_file_count"] > 0


def test_sensitive_files_are_withheld():

    result = build_llm_context(
        {},
        {
            ".env": "GROQ_API_KEY=gsk_secretvalue",
            "certs/server.pem": "-----BEGIN PRIVATE KEY-----",
            "main.py": "print('hi')",
        }
    )

    assert ".env" not in result["source_files"]
    assert "certs/server.pem" not in result["source_files"]
    assert "main.py" in result["source_files"]

    omitted = result["context_summary"]["omitted_files"]

    assert omitted[".env"] == "sensitive file withheld"

    prompt_text = str(result)

    assert "gsk_secretvalue" not in prompt_text


def test_lock_files_are_skipped():

    result = build_llm_context(
        {},
        {
            "package.json": '{"name": "app"}',
            "package-lock.json": "{" + "x" * 50000 + "}",
        }
    )

    assert "package-lock.json" not in result["source_files"]
    assert (
        result["context_summary"]["omitted_files"]["package-lock.json"]
        == "lock file"
    )


def test_secret_values_are_redacted_in_source_files():

    result = build_llm_context(
        {},
        {"config.py": 'SECRET_KEY = "django-insecure-abc123xyz"'}
    )

    content = result["source_files"]["config.py"]

    assert "django-insecure-abc123xyz" not in content
    assert "SECRET_KEY" in content
    assert "config.py" in result["context_summary"]["redacted_files"]


def test_budget_covers_metadata_and_summary():

    import json

    from app.services.llm_analyzer.prompt import build_user_prompt

    static = {"startup_commands": [{"command": "x" * 50, "reason": "y" * 50}] * 20}
    metadata = {"dependencies": [f"package-{index}" for index in range(200)]}
    files = {f"src/module_{index}.py": "value = 1\n" * 400 for index in range(120)}

    result = build_llm_context(static, files, metadata, max_total_chars=12000)

    serialized = json.dumps(result, separators=(",", ":"), ensure_ascii=False)

    # Whole context stays close to the budget (JSON escaping aside)
    assert len(serialized) < 12000 * 1.15
    assert len(result["context_summary"]["omitted_files"]) <= 25
    assert result["context_summary"]["omitted_file_count"] > 25

    # Prompt JSON is compact
    assert '": ' not in build_user_prompt({"a": 1, "b": [1, 2]})


def test_files_keep_minimum_budget_with_huge_metadata():

    metadata = {"dependencies": [f"package-{index}" for index in range(5000)]}

    result = build_llm_context({}, {"main.py": "print(1)\n" * 100}, metadata, max_total_chars=8000)

    assert "main.py" in result["source_files"]
