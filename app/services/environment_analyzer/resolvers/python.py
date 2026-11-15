
import re
import tomllib
from pathlib import PurePosixPath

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
from app.services.static_analyzer.startup import _python_module_from_path


FASTAPI_APP = re.compile(
    r"^(\w+)\s*(?::\s*[\w.]+\s*)?=\s*(?:fastapi\.)?FastAPI\(", re.M
)
FLASK_APP = re.compile(r"^(\w+)\s*=\s*(?:flask\.)?Flask\(", re.M)
FASTAPI_ANYWHERE = re.compile(r"\bFastAPI\(")
# Module-level `app = create_app()` calling a function defined in the file
MODULE_CALL = re.compile(r"^(\w+)\s*(?::\s*[\w.]+\s*)?=\s*([A-Za-z_]\w*)\(\s*\)", re.M)
FACTORY_DEF = re.compile(r"^def\s+(create_app|get_application|get_app|make_app|build_app|create_application)\s*\(", re.M)
FLASK_FACTORY = re.compile(r"^def\s+(create_app)\s*\(", re.M)
MAIN_BLOCK = re.compile(r"""^if\s+__name__\s*==\s*["']__main__["']\s*:""", re.M)
STREAMLIT_IMPORT = re.compile(r"^\s*import\s+streamlit\b", re.M)
DJANGO_WSGI = re.compile(r"get_wsgi_application\s*\(")

PORT_PATTERNS = [
    re.compile(r"uvicorn\.run\([^)]*?port\s*=\s*(\d{2,5})"),
    re.compile(r"\.run\([^)]*?port\s*=\s*(\d{2,5})"),
    re.compile(
        r"(?:getenv|environ\.get)\(\s*[\"']PORT[\"']\s*,\s*[\"']?(\d{2,5})"
    ),
]

PROCFILE_PORT = re.compile(r"(?:--port[= ]|--bind[= ][\w.]*:|-b [\w.]*:)(\d{2,5})")

DEFAULT_PORTS = {
    "FastAPI": 8000,
    "Django": 8000,
    "Flask": 5000,
    "Streamlit": 8501,
    "Gradio": 7860,
}

ENTRY_NAMES = ("main.py", "app.py", "server.py", "wsgi.py", "asgi.py")


def _entry_order(paths: list[str]) -> list[str]:
    """Conventional entry files first."""

    return sorted(
        paths,
        key=lambda path: (
            PurePosixPath(path).name not in ENTRY_NAMES,
            len(PurePosixPath(path).parts),
            path,
        ),
    )


def _dependency_names(data: ResolverInput) -> set[str]:
    return set(
        data.component.framework_analysis.get("dependencies", [])
    )


IMPORT_NAME = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", re.M)


def _import_base(path: str, files: dict) -> str | None:
    """
    Directory the app must run from when it imports its sibling modules
    as top-level modules (e.g. src/api.py doing `from endpoints import x`
    where src/ is not a package). None when the project root works.
    """

    directory = str(PurePosixPath(path).parent)

    if directory == ".":
        return None

    def local(base: str, name: str) -> bool:
        prefix = "" if base == "." else f"{base}/"
        return f"{prefix}{name}.py" in files or any(
            other.startswith(f"{prefix}{name}/") for other in files
        )

    siblings = {
        name for name in IMPORT_NAME.findall(files[path])
        if local(directory, name)
    }

    if siblings and not any(local(".", name) for name in siblings):
        return directory

    return None


def _module_and_base(path: str, files: dict) -> tuple[str, str | None]:
    """Import path of the app module and the directory to run it from."""

    base = _import_base(path, files)
    relative = str(PurePosixPath(path).relative_to(base)) if base else path

    return _python_module_from_path(relative), base


def _fastapi_factory_app(files: dict, paths: list[str]):
    """
    Module-level `app = create_app()` where create_app builds a FastAPI
    instance in the same file.
    """

    for path in paths:
        content = files[path]

        if not FASTAPI_ANYWHERE.search(content):
            continue

        for match in MODULE_CALL.finditer(content):
            if re.search(rf"^def\s+{re.escape(match.group(2))}\s*\(", content, re.M):
                return path, match

    return None


INCLUDE_LINE = re.compile(r"^\s*(?:-r|-c|--requirement|--constraint)[\s=]+(\S+)", re.M)


def _requirement_files(files: dict, start: str) -> list[str]:
    """requirements.txt plus files it includes with -r / -c, recursively."""

    found = [start]

    for path in found:
        for match in INCLUDE_LINE.finditer(files.get(path, "")):
            # PurePosixPath drops "." segments: "." / "requirements/a.txt"
            included = str(PurePosixPath(path).parent / match.group(1))
            if included in files and included not in found:
                found.append(included)

    return found


def _resolve_package_manager(data: ResolverInput):
    """Return (package manager, dependency files, install, requires source)."""

    files = data.files
    requirements = find_file(files, "requirements.txt")
    pyproject = find_file(files, "pyproject.toml")

    if requirements:
        content = files[requirements]
        requires_source = bool(
            re.search(r"^\s*(?:-e\s+)?\.(?:\[.*\])?\s*$", content, re.M)
        )
        return (
            resolved("pip", "configuration", requirements),
            _requirement_files(files, requirements),
            resolved(
                f"pip install --no-cache-dir -r {requirements}",
                "configuration",
                requirements,
            ),
            requires_source,
        )

    if find_file(files, "Pipfile"):
        lock = find_file(files, "Pipfile.lock")
        command = (
            "pip install --no-cache-dir pipenv && "
            + (
                "pipenv install --system --deploy"
                if lock else "pipenv install --system --skip-lock"
            )
        )
        return (
            resolved("pipenv", "configuration", "Pipfile"),
            ["Pipfile"] + ([lock] if lock else []),
            resolved(command, "configuration", "Pipfile"),
            False,
        )

    if pyproject:
        try:
            config = tomllib.loads(files[pyproject])
        except tomllib.TOMLDecodeError:
            config = {}

        if find_file(files, "poetry.lock") or (
            "poetry" in config.get("tool", {})
            and not config.get("project", {}).get("dependencies")
        ):
            lock = find_file(files, "poetry.lock")
            return (
                resolved("poetry", "configuration", pyproject),
                [pyproject] + ([lock] if lock else []),
                resolved(
                    # Regenerate the lock only when it is missing or stale.
                    "pip install --no-cache-dir poetry && "
                    "poetry config virtualenvs.create false && "
                    "(poetry check --lock || poetry lock) && "
                    "poetry install --only main --no-interaction "
                    "--no-ansi --no-root",
                    "configuration",
                    pyproject,
                ),
                False,
            )

        if find_file(files, "uv.lock"):
            return (
                resolved("uv", "configuration", "uv.lock"),
                [pyproject, "uv.lock"],
                resolved(
                    "pip install --no-cache-dir uv && "
                    "uv pip install --system --no-cache -r pyproject.toml",
                    "configuration",
                    "uv.lock",
                ),
                False,
            )

        return (
            resolved("pip", "configuration", pyproject),
            [pyproject],
            resolved("pip install --no-cache-dir .", "configuration", pyproject),
            True,
        )

    if find_file(files, "setup.py"):
        return (
            resolved("pip", "configuration", "setup.py"),
            ["setup.py"],
            resolved("pip install --no-cache-dir .", "configuration", "setup.py"),
            True,
        )

    return (
        resolved("pip", "default", "No dependency manifest found"),
        [],
        unknown(),
        False,
    )


def _detect_port(data: ResolverInput, framework: str | None) -> ResolvedValue:

    procfile = find_file(data.files, "Procfile")

    if procfile:
        match = PROCFILE_PORT.search(data.files[procfile])
        if match and valid_port(match.group(1)):
            return resolved(int(match.group(1)), "configuration", f"{procfile}: {match.group(0)}")

    paths = source_files(data.files, ".py")

    for pattern in PORT_PATTERNS:
        found = first_match(data.files, paths, pattern)
        if found and valid_port(found[1].group(1)):
            path, match = found
            return resolved(int(match.group(1)), "source_code", f"{path}: {match.group(0)}")

    from_llm = llm_port(data)

    if from_llm:
        return from_llm

    if framework in DEFAULT_PORTS:
        port = DEFAULT_PORTS[framework]
        if framework == "Flask" and "gunicorn" in _dependency_names(data):
            port = 8000
        return resolved(port, "default", f"{framework} default port")

    return unknown()


def _resolve_start(
    data: ResolverInput,
    framework: str | None,
    port: int | None,
) -> tuple[ResolvedValue, ResolvedValue, list[str]]:
    """Return (start command, entrypoint, notes)."""

    files = data.files
    notes = []
    port = port or 8000
    dependencies = _dependency_names(data)
    paths = _entry_order(source_files(files, ".py"))

    procfile = find_file(files, "Procfile")

    if procfile:
        match = re.search(r"^web:\s*(.+)$", files[procfile], re.M)
        if match:
            return (
                resolved(match.group(1).strip(), "configuration", f"{procfile}: web"),
                unknown(),
                notes,
            )

    if framework == "FastAPI":
        found = first_match(files, paths, FASTAPI_APP) or _fastapi_factory_app(files, paths)
        if found:
            path, match = found
            module, base = _module_and_base(path, files)
            app_dir = f"--app-dir {base} " if base else ""
            return (
                resolved(
                    f"uvicorn {module}:{match.group(1)} {app_dir}"
                    f"--host 0.0.0.0 --port {port}",
                    "source_code",
                    f"{path}: {match.group(0).strip()}",
                ),
                resolved(path, "source_code", match.group(0).strip()),
                notes,
            )

        factory = first_match(
            files,
            [path for path in paths if FASTAPI_ANYWHERE.search(files[path])],
            FACTORY_DEF,
        )
        if factory:
            path, match = factory
            module, base = _module_and_base(path, files)
            app_dir = f"--app-dir {base} " if base else ""
            return (
                resolved(
                    f"uvicorn {module}:{match.group(1)} --factory {app_dir}"
                    f"--host 0.0.0.0 --port {port}",
                    "source_code",
                    f"{path}: def {match.group(1)}()",
                ),
                resolved(path, "source_code"),
                notes,
            )

    if framework == "Flask":
        found = first_match(files, paths, FLASK_APP)
        target = None

        base = None

        if found:
            path, match = found
            module, base = _module_and_base(path, files)
            target = f"{module}:{match.group(1)}"
        else:
            found = first_match(files, paths, FLASK_FACTORY)
            if found:
                path, match = found
                module, base = _module_and_base(path, files)
                target = f"{module}:create_app()"

        if target:
            if "gunicorn" in dependencies:
                chdir = f"--chdir {base} " if base else ""
                command = f"gunicorn {chdir}--bind 0.0.0.0:{port} {target}"
            else:
                command = (
                    f"flask --app {target} run --host 0.0.0.0 --port {port}"
                )
                notes.append(
                    "Flask development server used because gunicorn is "
                    "not a dependency"
                )
            return (
                resolved(command, "source_code", f"{path}: {match.group(0).strip()}"),
                resolved(path, "source_code", match.group(0).strip()),
                notes,
            )

    if framework == "Django":
        manage = find_file(files, "manage.py")
        wsgi = first_match(
            files,
            [path for path in paths if PurePosixPath(path).name == "wsgi.py"],
            DJANGO_WSGI,
        )

        if wsgi and "gunicorn" in dependencies:
            module = _python_module_from_path(wsgi[0])
            return (
                resolved(
                    f"gunicorn --bind 0.0.0.0:{port} {module}:application",
                    "source_code",
                    f"{wsgi[0]}: get_wsgi_application()",
                ),
                resolved(wsgi[0], "source_code"),
                notes,
            )

        if manage:
            notes.append(
                "Django development server used because gunicorn is not "
                "a dependency"
            )
            return (
                resolved(
                    f"python manage.py runserver 0.0.0.0:{port}",
                    "static_analysis",
                    "manage.py",
                ),
                resolved(manage, "source_code"),
                notes,
            )

    if framework == "Streamlit":
        found = first_match(files, paths, STREAMLIT_IMPORT)
        if found:
            return (
                resolved(
                    f"streamlit run {found[0]} --server.port={port} "
                    "--server.address=0.0.0.0",
                    "source_code",
                    f"{found[0]}: import streamlit",
                ),
                resolved(found[0], "source_code"),
                notes,
            )

    found = first_match(files, paths, MAIN_BLOCK)

    if found and PurePosixPath(found[0]).name in ENTRY_NAMES + ("manage.py",):
        return (
            resolved(f"python {found[0]}", "source_code", f"{found[0]}: __main__ block"),
            resolved(found[0], "source_code"),
            notes,
        )

    from_llm = llm_start_command(data)

    if from_llm:
        entry = data.llm_value("execution", "entrypoint")
        return (
            from_llm,
            resolved(entry, "llm") if entry else unknown(),
            notes,
        )

    if found:
        return (
            resolved(f"python {found[0]}", "source_code", f"{found[0]}: __main__ block"),
            resolved(found[0], "source_code"),
            notes,
        )

    return unknown(), unknown(), notes


def resolve_python(data: ResolverInput) -> ResolverOutput:

    framework_name = data.component.primary_framework
    framework = (
        resolved(framework_name, "configuration", "dependency manifest")
        if framework_name else unknown()
    )

    package_manager, dependency_files, install, requires_source = (
        _resolve_package_manager(data)
    )

    port = _detect_port(data, framework_name)
    start, entrypoint, notes = _resolve_start(data, framework_name, port.value)

    kind = "server" if framework_name else "unknown"

    if kind == "unknown":
        llm_type = str(data.llm_value("project_type") or "").lower()
        if "worker" in llm_type:
            kind = "worker"
        elif "cli" in llm_type or "library" in llm_type:
            kind = "cli"
        elif port.source in ("configuration", "source_code", "llm"):
            kind = "server"

    if kind not in ("server",):
        port = port if port.source != "default" else unknown()

    return ResolverOutput(
        runtime="python",
        framework=framework,
        application_kind=kind,
        package_manager=package_manager,
        dependency_files=dependency_files,
        install_command=install,
        build_command=unknown(),
        build_output=unknown(),
        entrypoint=entrypoint,
        start_command=start,
        port=port,
        install_requires_source=requires_source,
        notes=notes,
    )
