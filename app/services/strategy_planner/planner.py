
import logging
import shlex
from typing import Callable

from app.services.environment_analyzer.schema import RuntimeConfig
from app.services.strategy_planner.schema import BuildStrategy


logger = logging.getLogger(__name__)


class StrategyPlanningError(Exception):
    """No strategy can be planned for the runtime configuration."""


COMMON_IGNORE = [
    ".git",
    ".gitignore",
    ".env",
    ".env.*",
    "!.env.example",
    "**/*.pem",
    "**/*.key",
    "Dockerfile*",
    ".dockerignore",
    "docker-compose*.yml",
    "compose*.yml",
    ".idea",
    ".vscode",
    "*.log",
]

RUNTIME_IGNORE = {
    "python": [
        "__pycache__", "**/__pycache__", "*.pyc", ".venv", "venv",
        ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
        ".coverage", "htmlcov",
    ],
    "node": [
        "node_modules", "**/node_modules", "npm-debug.log*",
        "yarn-error.log*", ".next", "dist", "build", "coverage",
        ".turbo", ".cache",
    ],
    "java": ["target", "build", ".gradle", "out", "*.iml"],
    "go": ["bin", "*.test", "coverage.out"],
}

SHELL_TOKENS = ("$", "&&", "||", ";", "|", ">", "<", "`", "*")

NGINX_IMAGE = "nginxinc/nginx-unprivileged:1.27-alpine"
NGINX_PORT = 8080


def _dockerignore(runtime: str) -> list[str]:
    return COMMON_IGNORE + RUNTIME_IGNORE.get(runtime, [])


def _command(command: str) -> tuple[list[str], bool]:
    """Exec-form arguments, or a shell invocation when required."""

    if any(token in command for token in SHELL_TOKENS):
        return ["sh", "-c", command], True

    try:
        return shlex.split(command), False
    except ValueError:
        return ["sh", "-c", command], True


def _base(config: RuntimeConfig, name: str, runtime_image: str) -> dict:
    """Fields shared by all strategies."""

    port = config.port.value if config.application_kind != "cli" else None

    return {
        "strategy_name": name,
        "runtime": config.runtime.value,
        "runtime_version": str(config.runtime_version.value),
        "build_context": config.app_root,
        "runtime_image": runtime_image,
        "expose_port": port,
        "runtime_env_required": [
            variable.name for variable in config.environment_variables
            if variable.required
        ],
        "dockerignore": _dockerignore(config.runtime.value),
        "notes": list(config.notes),
    }


# ------------------------------------------------------------------
# Python
# ------------------------------------------------------------------

def plan_python(config: RuntimeConfig) -> BuildStrategy:

    version = config.runtime_version.value
    image = f"python:{version}-slim"
    command, use_shell = _command(config.start_command.value)

    env = {
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "PIP_NO_CACHE_DIR": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    }

    if config.port.is_known:
        env["PORT"] = str(config.port.value)

    if config.framework.value == "Gradio":
        env["GRADIO_SERVER_NAME"] = "0.0.0.0"

    return BuildStrategy(
        **_base(config, "python", image),
        system_packages=config.system_packages,
        dependency_files=config.dependency_files,
        copy_source_before_install=config.install_requires_source,
        install_command=config.install_command.value,
        production_install_command=config.install_command.value,
        env=env,
        start_command=command,
        use_shell=use_shell,
    )


# ------------------------------------------------------------------
# Node.js
# ------------------------------------------------------------------

PRODUCTION_INSTALL = {
    ("npm", True): "npm ci --omit=dev",
    ("npm", False): "npm install --omit=dev",
    ("yarn", True): "yarn install --frozen-lockfile --production",
    ("yarn", False): "yarn install --production",
    ("pnpm", True): "pnpm install --frozen-lockfile --prod",
    ("pnpm", False): "pnpm install --prod",
    ("bun", True): "bun install --frozen-lockfile --production",
    ("bun", False): "bun install --production",
}

PRUNE = {
    "npm": "npm prune --omit=dev",
    "pnpm": "pnpm prune --prod",
}


def _node_image(config: RuntimeConfig) -> str:
    if config.package_manager.value == "bun":
        return "oven/bun:1-slim"
    return f"node:{config.runtime_version.value}-slim"


def _node_prepare(config: RuntimeConfig) -> str | None:
    if config.package_manager.value in ("yarn", "pnpm"):
        return "corepack enable"
    return None


def plan_node(config: RuntimeConfig) -> BuildStrategy:

    manager = config.package_manager.value or "npm"
    has_lock = len(config.dependency_files) > 1
    image = _node_image(config)
    prepare = _node_prepare(config)

    if config.application_kind == "static_site":
        output = config.build_output.value.strip("/")
        base = _base(config, "node_static_nginx", NGINX_IMAGE)
        base["expose_port"] = NGINX_PORT
        base["runtime_env_required"] = []

        return BuildStrategy(
            **base,
            multi_stage=True,
            builder_image=image,
            system_packages=config.system_packages,
            dependency_files=config.dependency_files,
            prepare_command=prepare,
            install_command=config.install_command.value,
            build_command=config.build_command.value,
            build_output=output,
            user="nginx",
            create_user=False,
            start_command=["nginx", "-g", "daemon off;"],
        )

    command, use_shell = _command(config.start_command.value)
    env = {"NODE_ENV": "production"}

    if config.port.is_known:
        env["PORT"] = str(config.port.value)

    production_install = PRODUCTION_INSTALL.get(
        (manager, has_lock), config.install_command.value
    )

    if config.build_command.is_known:
        prune = PRUNE.get(manager)
        notes = [] if prune else [
            f"Development dependencies are not pruned for {manager}"
        ]

        base = _base(config, "node_build", image)
        base["notes"] += notes

        return BuildStrategy(
            **base,
            multi_stage=True,
            builder_image=image,
            system_packages=config.system_packages,
            dependency_files=config.dependency_files,
            prepare_command=prepare,
            install_command=config.install_command.value,
            build_command=config.build_command.value,
            prune_command=prune,
            user="node" if manager != "bun" else "bun",
            create_user=False,
            env=env,
            start_command=command,
            use_shell=use_shell,
        )

    return BuildStrategy(
        **_base(config, "node", image),
        system_packages=config.system_packages,
        dependency_files=config.dependency_files,
        prepare_command=prepare,
        install_command=production_install,
        production_install_command=production_install,
        user="node" if manager != "bun" else "bun",
        create_user=False,
        env=env,
        start_command=command,
        use_shell=use_shell,
    )


# ------------------------------------------------------------------
# Java
# ------------------------------------------------------------------

def plan_java(config: RuntimeConfig) -> BuildStrategy:

    version = config.runtime_version.value
    manager = config.package_manager.value

    if manager == "maven":
        builder = f"maven:3.9-eclipse-temurin-{version}"
    elif config.has_wrapper_script:
        builder = f"eclipse-temurin:{version}-jdk"
    else:
        builder = f"gradle:jdk{version}"

    base = _base(config, f"java_{manager}", f"eclipse-temurin:{version}-jre")
    base["notes"].append("JAR selected from build output, excluding plain/sources JARs")

    return BuildStrategy(
        **base,
        multi_stage=True,
        builder_image=builder,
        dependency_files=config.dependency_files,
        install_command=config.install_command.value,
        build_command=config.build_command.value,
        build_output=config.build_output.value,
        env={"JAVA_TOOL_OPTIONS": "-XX:MaxRAMPercentage=75.0"}
        | ({"PORT": str(config.port.value)} if config.port.is_known else {}),
        start_command=["java", "-jar", "/app/app.jar"],
    )


# ------------------------------------------------------------------
# Go
# ------------------------------------------------------------------

def plan_go(config: RuntimeConfig) -> BuildStrategy:

    version = config.runtime_version.value

    return BuildStrategy(
        **_base(
            config, "go",
            "gcr.io/distroless/static-debian12:nonroot",
        ),
        multi_stage=True,
        builder_image=f"golang:{version}",
        dependency_files=config.dependency_files,
        install_command=config.install_command.value,
        build_command=config.build_command.value,
        build_output="/out/app",
        user="nonroot",
        create_user=False,
        env={"PORT": str(config.port.value)} if config.port.is_known else {},
        start_command=["/app/app"],
    )


# Runtime family -> planner. Register new languages here.
STRATEGY_PLANNERS: dict[str, Callable[[RuntimeConfig], BuildStrategy]] = {
    "python": plan_python,
    "node": plan_node,
    "java": plan_java,
    "go": plan_go,
}


def plan_strategy(config: RuntimeConfig) -> BuildStrategy:
    """Select and parameterize the image build strategy."""

    runtime = config.runtime.value
    planner = STRATEGY_PLANNERS.get(runtime)

    if planner is None:
        raise StrategyPlanningError(f"No build strategy for runtime '{runtime}'")

    if config.application_kind != "static_site" and not config.start_command.is_known:
        raise StrategyPlanningError("Start command is unknown")

    return planner(config)


def strategy_planner_node(state: dict) -> dict:
    """LangGraph node: plan the build strategy."""

    config = RuntimeConfig.model_validate(state.get("runtime_config") or {})

    try:
        strategy = plan_strategy(config)

    except StrategyPlanningError as error:
        return {
            "status": "failed",
            "errors": [{
                "stage": "strategy_planner",
                "error_type": "StrategyPlanningError",
                "message": str(error),
                "retryable": False,
            }]
        }

    logger.info(
        "Strategy: %s (%s)", strategy.strategy_name, strategy.runtime_image
    )

    return {"build_strategy": strategy.model_dump()}
