
import re

from app.services.environment_analyzer.schema import ExternalServiceSpec


# Dependency name -> (service name, service type)
SERVICE_DEPENDENCIES = {
    # PostgreSQL
    "psycopg2": ("PostgreSQL", "database"),
    "psycopg2-binary": ("PostgreSQL", "database"),
    "psycopg": ("PostgreSQL", "database"),
    "asyncpg": ("PostgreSQL", "database"),
    "pg": ("PostgreSQL", "database"),
    "pg-promise": ("PostgreSQL", "database"),
    "postgres": ("PostgreSQL", "database"),
    "org.postgresql:postgresql": ("PostgreSQL", "database"),
    # MySQL
    "mysqlclient": ("MySQL", "database"),
    "pymysql": ("MySQL", "database"),
    "mysql-connector-python": ("MySQL", "database"),
    "mysql": ("MySQL", "database"),
    "mysql2": ("MySQL", "database"),
    "com.mysql:mysql-connector-j": ("MySQL", "database"),
    "mysql:mysql-connector-java": ("MySQL", "database"),
    # MongoDB
    "pymongo": ("MongoDB", "database"),
    "motor": ("MongoDB", "database"),
    "mongoengine": ("MongoDB", "database"),
    "mongoose": ("MongoDB", "database"),
    "mongodb": ("MongoDB", "database"),
    "org.springframework.boot:spring-boot-starter-data-mongodb": ("MongoDB", "database"),
    # Redis
    "redis": ("Redis", "cache"),
    "ioredis": ("Redis", "cache"),
    "django-redis": ("Redis", "cache"),
    "org.springframework.boot:spring-boot-starter-data-redis": ("Redis", "cache"),
    # Message brokers
    "pika": ("RabbitMQ", "message_broker"),
    "aio-pika": ("RabbitMQ", "message_broker"),
    "amqplib": ("RabbitMQ", "message_broker"),
    "org.springframework.boot:spring-boot-starter-amqp": ("RabbitMQ", "message_broker"),
    "kafka-python": ("Kafka", "message_broker"),
    "confluent-kafka": ("Kafka", "message_broker"),
    "kafkajs": ("Kafka", "message_broker"),
    "org.springframework.kafka:spring-kafka": ("Kafka", "message_broker"),
    "celery": ("Celery broker", "message_broker"),
    # Search / storage
    "elasticsearch": ("Elasticsearch", "search"),
    "@elastic/elasticsearch": ("Elasticsearch", "search"),
    "boto3": ("AWS", "external_api"),
    "@aws-sdk/client-s3": ("Amazon S3", "object_storage"),
}

# Python packages needing OS libraries to build from source.
SYSTEM_PACKAGES = {
    "psycopg2": ["libpq-dev", "gcc"],
    "mysqlclient": ["default-libmysqlclient-dev", "pkg-config", "gcc"],
    "python-ldap": ["libldap2-dev", "libsasl2-dev", "gcc"],
}

# npm packages compiled with node-gyp when no prebuilt binary matches.
NODE_NATIVE_MODULES = {
    "bcrypt", "sqlite3", "better-sqlite3", "argon2", "node-sass",
    "canvas", "bufferutil", "utf-8-validate", "libxmljs", "node-gyp",
    "sodium-native", "leveldown", "re2",
}
NODE_BUILD_TOOLS = ["python3", "make", "g++"]

APT_PACKAGE = re.compile(r"^[a-z0-9][a-z0-9+.\-]{1,62}$")
MAX_LLM_SYSTEM_PACKAGES = 10


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def detect_external_services(
    dependencies: list[str],
    llm_services: list[dict],
) -> list[ExternalServiceSpec]:

    services: dict[str, ExternalServiceSpec] = {}

    for dependency in dependencies:
        match = SERVICE_DEPENDENCIES.get(dependency.lower())

        if match is None:
            continue

        name, service_type = match
        spec = services.setdefault(
            _key(name),
            ExternalServiceSpec(name=name, service_type=service_type),
        )

        if "configuration" not in spec.sources:
            spec.sources.append("configuration")

        spec.evidence = spec.evidence or f"dependency: {dependency}"

    for item in llm_services or []:

        if not isinstance(item, dict) or not item.get("name"):
            continue

        key = _key(item["name"])
        spec = services.get(key) or next(
            (
                existing for existing_key, existing in services.items()
                if existing_key in key or key in existing_key
            ),
            None,
        )

        if spec is None:
            spec = ExternalServiceSpec(
                name=item["name"],
                service_type=item.get("service_type") or "other",
                required=bool(item.get("required", True)),
                evidence=item.get("evidence"),
            )
            services[key] = spec

        if "llm" not in spec.sources:
            spec.sources.append("llm")

    return sorted(services.values(), key=lambda spec: spec.name)


def detect_system_packages(
    dependencies: list[str],
    runtime: str = "python",
) -> list[str]:
    """OS packages known to be required by the project's dependencies."""

    packages: list[str] = []

    if runtime == "node":
        if NODE_NATIVE_MODULES.intersection(dep.lower() for dep in dependencies):
            packages.extend(NODE_BUILD_TOOLS)
    else:
        for dependency in dependencies:
            for package in SYSTEM_PACKAGES.get(dependency.lower(), []):
                if package not in packages:
                    packages.append(package)

    return packages


def suggested_system_packages(
    llm_packages: list[str],
    known: list[str],
) -> list[str]:
    """
    LLM-suggested OS packages, syntactically validated. They are not
    installed in the first attempt (names are often outdated, e.g. taken
    from old READMEs); the repair step may use them if a build log shows
    a missing library.
    """

    suggestions: list[str] = []

    for package in (llm_packages or [])[:MAX_LLM_SYSTEM_PACKAGES]:
        if (
            isinstance(package, str)
            and APT_PACKAGE.match(package)
            and package not in known
            and package not in suggestions
        ):
            suggestions.append(package)

    return suggestions
