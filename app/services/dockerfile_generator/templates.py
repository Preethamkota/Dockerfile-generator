
import json
import shlex
from pathlib import PurePosixPath
from typing import Callable

from app.services.strategy_planner.schema import BuildStrategy


NGINX_SPA_CONFIG = """server {
    listen 8080;
    server_name _;
    root /usr/share/nginx/html;
    index index.html;

    location / {
        try_files $uri $uri/ /index.html;
    }
}"""

# JARs that are not the runnable application.
JAR_EXCLUDES = (
    "! -name '*-sources.jar' ! -name '*-javadoc.jar' "
    "! -name '*-plain.jar' ! -name 'original-*.jar' ! -name '*-tests.jar'"
)


class Lines:
    """Small builder that keeps blank lines between blocks."""

    def __init__(self):
        self.lines: list[str] = []

    def add(self, *lines: str) -> "Lines":
        self.lines.extend(lines)
        return self

    def block(self, *lines: str) -> "Lines":
        if self.lines and self.lines[-1] != "":
            self.lines.append("")
        self.lines.extend(lines)
        return self

    def render(self) -> str:
        return "\n".join(self.lines).strip() + "\n"


def _run(*commands: str) -> list[str]:
    """RUN instruction with one command per continuation line."""

    commands = [command for command in commands if command]

    if len(commands) == 1:
        return [f"RUN {commands[0]}"]

    lines = [f"RUN {commands[0]} \\"]
    lines += [f"    && {command} \\" for command in commands[1:-1]]
    lines.append(f"    && {commands[-1]}")

    return lines


def _env(env: dict[str, str]) -> list[str]:

    if not env:
        return []

    items = [f"{name}={json.dumps(value)}" for name, value in env.items()]

    if len(items) == 1:
        return [f"ENV {items[0]}"]

    return (
        [f"ENV {items[0]} \\"]
        + [f"    {item} \\" for item in items[1:-1]]
        + [f"    {items[-1]}"]
    )


def _copy_dependency_files(files: list[str]) -> list[str]:
    """COPY manifests before the source for layer caching."""

    top_level = [path for path in files if "/" not in path]
    nested = [path for path in files if "/" in path]

    lines = []

    if top_level:
        lines.append(f"COPY {' '.join(top_level)} ./")

    for path in nested:
        lines.append(f"COPY {path} ./{PurePosixPath(path).parent}/")

    return lines


def _command(strategy: BuildStrategy) -> str:
    return f"CMD {json.dumps(strategy.start_command)}"


def _debian_user(strategy: BuildStrategy) -> list[str]:
    return _run(
        f"groupadd --system --gid {strategy.user_id} {strategy.user}",
        f"useradd --system --uid {strategy.user_id} --gid {strategy.user} "
        f"--no-create-home --shell /usr/sbin/nologin {strategy.user}",
    )


def _apt_install(packages: list[str]) -> list[str]:

    if not packages:
        return []

    return _run(
        "apt-get update",
        "apt-get install -y --no-install-recommends "
        + " ".join(sorted(packages)),
        "rm -rf /var/lib/apt/lists/*",
    )


def _expose(strategy: BuildStrategy) -> list[str]:
    return [f"EXPOSE {strategy.expose_port}"] if strategy.expose_port else []


# ------------------------------------------------------------------
# Python
# ------------------------------------------------------------------

def render_python(strategy: BuildStrategy) -> str:

    out = Lines()
    out.add(f"FROM {strategy.runtime_image}")
    out.block(*_env(strategy.env))
    out.block(f"WORKDIR {strategy.working_dir}")
    out.block(*_apt_install(strategy.system_packages))
    out.block(*_debian_user(strategy))

    if strategy.install_command:
        if strategy.copy_source_before_install or not strategy.dependency_files:
            out.block("COPY . .", *_run(strategy.install_command))
        else:
            out.block(
                *_copy_dependency_files(strategy.dependency_files),
                *_run(strategy.install_command),
            )
            out.block("COPY . .")
    else:
        out.block("COPY . .")

    out.block(f"USER {strategy.user}")
    out.block(*_expose(strategy))
    out.block(_command(strategy))

    return out.render()


# ------------------------------------------------------------------
# Node.js
# ------------------------------------------------------------------

def _node_install_steps(strategy: BuildStrategy) -> list[str]:

    # Build tools for native modules (node-gyp) when required.
    lines = list(_apt_install(strategy.system_packages))

    if strategy.prepare_command:
        lines += _run(strategy.prepare_command)

    if strategy.dependency_files:
        lines += _copy_dependency_files(strategy.dependency_files)

    if strategy.install_command:
        lines += _run(strategy.install_command)

    return lines


def render_node(strategy: BuildStrategy) -> str:

    out = Lines()
    out.add(f"FROM {strategy.runtime_image}")
    out.block(*_env(strategy.env))
    out.block(f"WORKDIR {strategy.working_dir}")
    out.block(*_node_install_steps(strategy))
    out.block("COPY . .")
    out.block(f"USER {strategy.user}")
    out.block(*_expose(strategy))
    out.block(_command(strategy))

    return out.render()


def render_node_build(strategy: BuildStrategy) -> str:

    out = Lines()
    out.add(f"FROM {strategy.builder_image} AS builder")
    out.block(f"WORKDIR {strategy.working_dir}")
    out.block(*_node_install_steps(strategy))
    out.block("COPY . .")
    out.block(*_run(strategy.build_command, strategy.prune_command))

    out.block(f"FROM {strategy.runtime_image}")
    out.block(*_env(strategy.env))
    out.block(f"WORKDIR {strategy.working_dir}")

    if strategy.prepare_command:
        out.block(*_run(strategy.prepare_command))

    out.block(f"COPY --from=builder {strategy.working_dir} ./")
    out.block(f"USER {strategy.user}")
    out.block(*_expose(strategy))
    out.block(_command(strategy))

    return out.render()


def render_node_static(strategy: BuildStrategy) -> str:

    out = Lines()
    out.add(f"FROM {strategy.builder_image} AS builder")
    out.block(f"WORKDIR {strategy.working_dir}")
    out.block(*_node_install_steps(strategy))
    out.block("COPY . .")
    out.block(*_run(strategy.build_command))

    out.block(f"FROM {strategy.runtime_image}")
    out.block(
        "COPY <<'EOF' /etc/nginx/conf.d/default.conf",
        NGINX_SPA_CONFIG,
        "EOF",
    )
    out.block(
        f"COPY --from=builder {strategy.working_dir}/{strategy.build_output} "
        "/usr/share/nginx/html"
    )
    out.block(f"USER {strategy.user}")
    out.block(*_expose(strategy))
    out.block(_command(strategy))

    return out.render()


# ------------------------------------------------------------------
# Java
# ------------------------------------------------------------------

def render_java(strategy: BuildStrategy) -> str:

    output = strategy.build_output or "target"
    candidates = f"find . -path '*/{output}/*.jar' {JAR_EXCLUDES}"
    # Prefer an executable Spring Boot JAR (contains BOOT-INF/); in
    # multi-module builds library JARs sit next to it. Otherwise take
    # the JAR with the shortest path.
    select_jar = (
        f"JAR=$(for f in $({candidates}); do "
        "if jar tf \"$f\" | grep -q '^BOOT-INF/'; then echo \"$f\"; break; fi; done)"
    )
    fallback_jar = (
        f'if [ -z "$JAR" ]; then JAR=$({candidates} '
        "| awk '{ print length, $0 }' | sort -n | head -n 1 | cut -d' ' -f2-); fi"
    )

    build = strategy.build_command

    if build.startswith("./gradlew"):
        build = f"chmod +x gradlew && {build}"

    out = Lines()
    out.add(f"FROM {strategy.builder_image} AS builder")
    out.block(f"WORKDIR {strategy.working_dir}")

    if strategy.dependency_files and strategy.install_command:
        out.block(
            *_copy_dependency_files(strategy.dependency_files),
            *_run(strategy.install_command),
        )

    out.block("COPY . .")
    out.block(*_run(
        build,
        select_jar,
        fallback_jar,
        'test -n "$JAR"',
        f'cp "$JAR" {strategy.working_dir}/app.jar',
    ))

    out.block(f"FROM {strategy.runtime_image}")
    out.block(*_env(strategy.env))
    out.block(f"WORKDIR {strategy.working_dir}")
    out.block(*_debian_user(strategy))
    out.block(
        f"COPY --from=builder {strategy.working_dir}/app.jar "
        f"{strategy.working_dir}/app.jar"
    )
    out.block(f"USER {strategy.user}")
    out.block(*_expose(strategy))
    out.block(_command(strategy))

    return out.render()


# ------------------------------------------------------------------
# Go
# ------------------------------------------------------------------

def render_go(strategy: BuildStrategy) -> str:

    out = Lines()
    out.add(f"FROM {strategy.builder_image} AS builder")
    out.block("WORKDIR /src")

    if strategy.dependency_files:
        out.block(
            *_copy_dependency_files(strategy.dependency_files),
            *_run(strategy.install_command),
        )

    out.block("COPY . .")
    out.block(*_run(strategy.build_command))

    out.block(f"FROM {strategy.runtime_image}")
    out.block(*_env(strategy.env))
    out.block(f"WORKDIR {strategy.working_dir}")
    out.block(f"COPY --from=builder {strategy.build_output} {strategy.working_dir}/app")
    out.block(f"USER {strategy.user}")
    out.block(*_expose(strategy))
    out.block(f"ENTRYPOINT {json.dumps(strategy.start_command)}")

    return out.render()


# Strategy name -> renderer. Register new strategies here.
RENDERERS: dict[str, Callable[[BuildStrategy], str]] = {
    "python": render_python,
    "node": render_node,
    "node_build": render_node_build,
    "node_static_nginx": render_node_static,
    "java_maven": render_java,
    "java_gradle": render_java,
    "go": render_go,
}


def render_dockerfile(strategy: BuildStrategy) -> str:

    renderer = RENDERERS.get(strategy.strategy_name)

    if renderer is None:
        raise KeyError(f"No template for strategy '{strategy.strategy_name}'")

    return renderer(strategy)


def render_dockerignore(strategy: BuildStrategy) -> str:
    return "\n".join(strategy.dockerignore) + "\n"


def quote_command(arguments: list[str]) -> str:
    """Human-readable form of an exec-form command."""

    return " ".join(shlex.quote(argument) for argument in arguments)
