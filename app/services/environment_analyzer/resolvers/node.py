
import json
import re
import shlex

from app.services.environment_analyzer.resolvers.base import (
    ResolverInput,
    ResolverOutput,
    find_file,
    first_match,
    llm_port,
    llm_start_command,
    source_files,
    valid_port,
)
from app.services.environment_analyzer.schema import (
    ResolvedValue,
    resolved,
    unknown,
)


LOCK_FILES = [
    ("pnpm-lock.yaml", "pnpm"),
    ("yarn.lock", "yarn"),
    ("bun.lockb", "bun"),
    ("bun.lock", "bun"),
    ("package-lock.json", "npm"),
]

INSTALL_COMMANDS = {
    ("npm", True): "npm ci",
    ("npm", False): "npm install",
    ("yarn", True): "yarn install --frozen-lockfile",
    ("yarn", False): "yarn install",
    ("pnpm", True): "pnpm install --frozen-lockfile",
    ("pnpm", False): "pnpm install",
    ("bun", True): "bun install --frozen-lockfile",
    ("bun", False): "bun install",
}

# Scripts that start development servers, not production processes.
DEV_SERVER_MARKERS = (
    "react-scripts start", "vite", "ng serve", "vue-cli-service serve",
    "webpack serve", "webpack-dev-server", "next dev", "parcel",
)

PORT_PATTERNS = [
    re.compile(r"\.listen\(\s*(\d{2,5})\b"),
    re.compile(r"PORT\s*(?:\|\||\?\?)\s*[\"']?(\d{2,5})"),
    re.compile(r"\bport\s*[:=]\s*(\d{2,5})\b"),
]

SCRIPT_PORT = re.compile(r"(?:-p|--port)[= ](\d{2,5})")

JS_EXTENSIONS = (".js", ".mjs", ".cjs", ".ts")

STATIC_SITE_PORT = 8080


def _load_package_json(data: ResolverInput) -> tuple[str | None, dict]:

    path = find_file(data.files, "package.json")

    if path is None:
        return None, {}

    try:
        package = json.loads(data.files[path])
    except json.JSONDecodeError:
        return path, {}

    return path, package if isinstance(package, dict) else {}


def _resolve_package_manager(data: ResolverInput, package: dict):

    declared = package.get("packageManager")

    if isinstance(declared, str) and "@" in declared:
        name = declared.split("@", 1)[0]
        if name in ("npm", "yarn", "pnpm", "bun"):
            lock = next(
                (file for file, tool in LOCK_FILES
                 if tool == name and find_file(data.files, file)),
                None,
            )
            return resolved(name, "configuration", f"packageManager: {declared}"), lock

    for lock_file, tool in LOCK_FILES:
        lock = find_file(data.files, lock_file)
        if lock:
            return resolved(tool, "configuration", lock), lock

    return resolved("npm", "default", "No lock file found"), None


def _run(manager: str, script: str) -> str:
    if manager == "npm":
        return f"npm run {script}"
    if manager == "bun":
        return f"bun run {script}"
    return f"{manager} {script}"


def _is_dev_server(command: str) -> bool:
    return any(marker in command for marker in DEV_SERVER_MARKERS)


def _static_output_dir(data: ResolverInput, framework: str | None, package: dict) -> ResolvedValue:

    angular = find_file(data.files, "angular.json")

    if angular:
        match = re.search(r'"outputPath"\s*:\s*"([^"]+)"', data.files[angular])
        if match:
            path = match.group(1).rstrip("/")
            # Angular 17+ application builder writes to <outputPath>/browser
            if '"@angular-devkit/build-angular:application"' in data.files[angular]:
                path += "/browser"
            return resolved(path, "configuration", f"{angular}: outputPath")

    for name in ("vite.config.js", "vite.config.ts", "vite.config.mjs", "vite.config.mts"):
        config = find_file(data.files, name)
        if config:
            match = re.search(r"outDir\s*:\s*[\"']([^\"']+)", data.files[config])
            if match:
                return resolved(match.group(1), "configuration", f"{config}: outDir")
            return resolved("dist", "default", "Vite default output directory")

    scripts = package.get("scripts", {}) or {}

    if "react-scripts build" in str(scripts.get("build", "")):
        return resolved("build", "default", "Create React App output directory")

    return resolved("dist", "default", "Common frontend build output directory")


def _detect_port(data: ResolverInput, scripts: dict) -> ResolvedValue:

    for name in ("start", "serve"):
        script = scripts.get(name)
        if isinstance(script, str):
            match = SCRIPT_PORT.search(script)
            if match and valid_port(match.group(1)):
                return resolved(int(match.group(1)), "configuration", f"scripts.{name}: {script}")

    paths = source_files(data.files, *JS_EXTENSIONS)

    for pattern in PORT_PATTERNS:
        found = first_match(data.files, paths, pattern)
        if found and valid_port(found[1].group(1)):
            path, match = found
            return resolved(int(match.group(1)), "source_code", f"{path}: {match.group(0)}")

    return llm_port(data) or resolved(3000, "default", "Common Node.js server port")


def _start_from_script(script: str, manager: str) -> tuple[str, str]:
    """
    Run simple `node file` scripts directly so that node, not the
    package manager, receives container signals.
    """

    try:
        parts = shlex.split(script)
    except ValueError:
        return _run(manager, "start"), "medium"

    if parts and parts[0] == "nodemon":
        parts[0] = "node"

    if (
        len(parts) >= 2
        and parts[0] == "node"
        and not any(token in script for token in ("&&", "||", ";", "|", "$"))
    ):
        return " ".join(shlex.quote(part) for part in parts), "high"

    return ("npm start" if manager == "npm" else _run(manager, "start")), "high"


def resolve_node(data: ResolverInput) -> ResolverOutput:

    notes = []
    component = data.component
    package_path, package = _load_package_json(data)
    scripts = package.get("scripts", {})
    scripts = scripts if isinstance(scripts, dict) else {}

    manager, lock = _resolve_package_manager(data, package)
    tool = manager.value

    dependency_files = [package_path] if package_path else []
    if lock:
        dependency_files.append(lock)

    install = (
        resolved(
            INSTALL_COMMANDS[(tool, lock is not None)],
            "configuration" if lock else "default",
            lock or package_path,
        )
        if package_path else unknown()
    )

    server = component.server_framework
    frontend = component.frontend_framework
    framework_name = server or frontend
    framework = (
        resolved(framework_name, "configuration", package_path)
        if framework_name else unknown()
    )

    build_script = scripts.get("build")
    build = (
        resolved(_run(tool, "build"), "configuration", f"scripts.build: {build_script}")
        if isinstance(build_script, str) and build_script.strip() else unknown()
    )

    start_script = scripts.get("start")
    start_script = start_script if isinstance(start_script, str) else ""

    # Frontend without a server: build static files and serve with nginx.
    if frontend and not server and build.is_known:
        output = _static_output_dir(data, frontend, package)
        return ResolverOutput(
            runtime="node",
            framework=framework,
            application_kind="static_site",
            package_manager=manager,
            dependency_files=dependency_files,
            install_command=install,
            build_command=build,
            build_output=output,
            entrypoint=unknown(),
            start_command=resolved(
                "nginx -g 'daemon off;'", "default",
                "Static files served by nginx",
            ),
            port=resolved(STATIC_SITE_PORT, "default", "Unprivileged nginx port"),
            notes=[f"{frontend} application built to static files"],
        )

    entrypoint = unknown()

    if start_script and not _is_dev_server(start_script):
        command, confidence = _start_from_script(start_script, tool)
        start = resolved(command, "configuration", f"scripts.start: {start_script}", confidence)
        if "nodemon" in start_script:
            notes.append("nodemon replaced by node for production")

    elif server == "Next.js":
        start = resolved(
            "npx next start", "default", "Next.js production server"
        )

    elif isinstance(package.get("main"), str):
        main = package["main"]
        start = resolved(f"node {main}", "configuration", f"package.json main: {main}")
        entrypoint = resolved(main, "configuration")

    else:
        start = llm_start_command(data) or unknown()

        if not start.is_known:
            node_entries = [
                item["file"] for item in data.static_analysis.get("entrypoints", [])
                if item.get("language") == "javascript"
                and item.get("file") in data.files
            ]
            if node_entries:
                start = resolved(
                    f"node {node_entries[0]}", "static_analysis",
                    "Conventional entry file",
                )
                entrypoint = resolved(node_entries[0], "static_analysis")

    if start_script and _is_dev_server(start_script):
        notes.append(f"Start script '{start_script}' is a development server")

    llm_type = str(data.llm_value("project_type") or "").lower()
    kind = "server"

    if not server and ("cli" in llm_type or "library" in llm_type):
        kind = "cli"
    elif not server and "worker" in llm_type:
        kind = "worker"

    port = _detect_port(data, scripts) if kind == "server" else unknown()

    return ResolverOutput(
        runtime="node",
        framework=framework,
        application_kind=kind,
        package_manager=manager,
        dependency_files=dependency_files,
        install_command=install,
        build_command=build,
        build_output=unknown(),
        entrypoint=entrypoint,
        start_command=start,
        port=port,
        notes=notes,
    )
