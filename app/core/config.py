from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    APP_NAME: str = "Dockerfile Generator"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    API_V1_PREFIX: str = "/api/v1"

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "gemma4"

    # Groq LLM provider
    GROQ_API_KEY: SecretStr | None = None
    GROQ_MODEL: str = "openai/gpt-oss-120b"

    # LLM behaviour
    LLM_TEMPERATURE: float = 0.0
    LLM_TIMEOUT_SECONDS: float = 60.0
    # Transport-level retries (rate limits, connection errors),
    # handled by the Groq client with exponential backoff.
    LLM_MAX_RETRIES: int = 2
    # Waits (following the provider's retry-after) when a per-minute
    # token or request limit is hit, on top of client retries.
    LLM_RATE_LIMIT_RETRIES: int = 3
    # Attempts to obtain a schema-valid response from the model.
    LLM_MAX_OUTPUT_ATTEMPTS: int = 2
    LLM_STRUCTURED_OUTPUT_METHOD: Literal[
        "function_calling", "json_mode", "json_schema"
    ] = "function_calling"

    # LLM context limits
    LLM_CONTEXT_MAX_FILE_CHARS: int = 12_000
    LLM_CONTEXT_MAX_TOTAL_CHARS: int = 48_000

    # Persistence
    PERSISTENCE_BACKEND: Literal["postgres", "memory"] = "postgres"
    DATABASE_URL: SecretStr | None = None
    DB_POOL_MAX_SIZE: int = 10
    DB_CONNECT_TIMEOUT_SECONDS: float = 10.0

    # Project stacks the pipeline accepts (see environment_analyzer/stacks.py)
    SUPPORTED_STACKS: list[str] = ["python", "express", "spring_boot"]

    # Pipeline execution
    STORAGE_DIR: str = "storage"
    PIPELINE_WORKERS: int = 2
    AUTO_RESUME_INTERRUPTED: bool = False

    # Uploads
    MAX_UPLOAD_MB: int = 50
    MAX_EXTRACTED_MB: int = 200
    MAX_ARCHIVE_FILES: int = 10_000
    MAX_COMPRESSION_RATIO: int = 100

    # Docker build validation
    DOCKER_BINARY: str = "docker"
    MAX_BUILD_ATTEMPTS: int = 3
    DOCKER_BUILD_TIMEOUT_SECONDS: int = 900
    DOCKER_COMMAND_TIMEOUT_SECONDS: int = 60
    DOCKER_MAX_CONTEXT_MB: int = 200
    DOCKER_MAX_CONTEXT_FILES: int = 20_000
    DOCKER_MAX_LOG_CHARS: int = 200_000
    DOCKER_KEEP_IMAGES: bool = False
    DOCKER_SMOKE_TEST: bool = True
    DOCKER_SMOKE_TEST_SECONDS: int = 5
    DOCKER_SMOKE_MEMORY: str = "512m"
    DOCKER_SMOKE_CPUS: str = "1"
    DOCKER_SMOKE_PIDS_LIMIT: int = 256

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
