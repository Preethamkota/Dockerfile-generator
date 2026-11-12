
import pytest

from app.utils.redaction import (
    REDACTED,
    is_sensitive_file,
    redact_secrets,
)


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "backend/.env",
        ".env.production",
        ".env.local",
        "certs/server.pem",
        "keys/private.key",
        "id_rsa",
        ".npmrc",
        "config/secrets.yaml",
        "service-account.json",
        "infra/terraform.tfstate",
    ],
)
def test_sensitive_files_are_detected(path):

    assert is_sensitive_file(path) is True


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        ".env.sample",
        "app/main.py",
        "package.json",
        "config/settings.py",
        "src/keyboard.js",
    ],
)
def test_regular_files_are_not_sensitive(path):

    assert is_sensitive_file(path) is False


def test_quoted_secret_assignment_is_redacted():

    content = 'API_KEY = "abcd1234efgh5678"\nDEBUG = True'

    result = redact_secrets(content, "settings.py")

    assert "abcd1234efgh5678" not in result
    assert "API_KEY" in result
    assert REDACTED in result
    assert "DEBUG = True" in result


def test_environment_references_are_preserved():

    content = (
        'password = os.environ["DB_PASSWORD"]\n'
        'token = os.getenv("API_TOKEN")\n'
        "const secret = process.env.JWT_SECRET;\n"
    )

    result = redact_secrets(content, "app.py")

    assert result == content


def test_config_file_secret_values_are_redacted():

    content = (
        "server:\n"
        "  port: 8080\n"
        "spring.datasource.password: supersecret\n"
        "db_password: ${DB_PASSWORD}\n"
    )

    result = redact_secrets(content, "application.yml")

    assert "supersecret" not in result
    assert "port: 8080" in result
    assert "${DB_PASSWORD}" in result


def test_env_template_keeps_names_and_non_secret_values():

    content = "PORT=8000\nSECRET_KEY=real-looking-secret\nDEBUG=false\n"

    result = redact_secrets(content, ".env.example")

    assert "PORT=8000" in result
    assert "SECRET_KEY=" in result
    assert "real-looking-secret" not in result


def test_url_credentials_are_redacted():

    content = 'DATABASE_URL = "postgres://admin:hunter22@db:5432/app"'

    result = redact_secrets(content, "config.py")

    assert "hunter22" not in result
    assert "db:5432/app" in result


def test_known_token_formats_are_redacted():

    content = (
        "aws = AKIAABCDEFGHIJKLMNOP\n"
        "groq = gsk_abcdefghijklmnopqrstuvwxyz123456\n"
        "gh = ghp_abcdefghijklmnopqrstuvwxyz1234567890\n"
    )

    result = redact_secrets(content, "notes.md")

    assert "AKIAABCDEFGHIJKLMNOP" not in result
    assert "gsk_abcdefghijklmnopqrstuvwxyz123456" not in result
    assert "ghp_abcdefghijklmnopqrstuvwxyz1234567890" not in result


def test_private_key_blocks_are_redacted():

    content = (
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEA\n"
        "-----END RSA PRIVATE KEY-----\n"
    )

    result = redact_secrets(content, "README.md")

    assert "MIIEowIBAAKCAQEA" not in result
    assert REDACTED in result


def test_plain_code_is_unchanged():

    content = (
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        "tokens = tokenize(text)\n"
    )

    assert redact_secrets(content, "main.py") == content


def test_dependency_versions_are_not_redacted():

    content = (
        '{"dependencies": {"jsonwebtoken": "^9.0.0", '
        '"passport-token": "~1.2", "secret-handshake": "1.0.0", '
        '"csrf-token": "latest", "next-auth-token": "2.0.0-beta.3"}}'
    )

    assert redact_secrets(content, "package.json") == content


def test_numeric_looking_secret_with_letters_is_still_redacted():

    content = 'api_key = "9f8e7d6c5b4a3210fedcba"'

    result = redact_secrets(content, "settings.py")

    assert "9f8e7d6c5b4a3210fedcba" not in result
