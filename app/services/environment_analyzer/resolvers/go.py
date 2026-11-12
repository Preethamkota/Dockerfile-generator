
import re
from pathlib import PurePosixPath

from app.services.environment_analyzer.resolvers.base import (
    ResolverInput,
    ResolverOutput,
    find_file,
    first_match,
    llm_port,
    source_files,
    valid_port,
)
from app.services.environment_analyzer.schema import resolved, unknown


MAIN_PACKAGE = re.compile(r"^package\s+main\b[\s\S]*?^func\s+main\s*\(", re.M)
LISTEN_PORT = re.compile(r"(?:ListenAndServe|Listen|Run)\(\s*\"[^\"]*:(\d{2,5})\"")


def resolve_go(data: ResolverInput) -> ResolverOutput:

    files = data.files
    paths = source_files(files, ".go")

    main = first_match(files, paths, MAIN_PACKAGE)
    package_dir = str(PurePosixPath(main[0]).parent) if main else "."
    target = "." if package_dir == "." else f"./{package_dir}"

    found = first_match(files, paths, LISTEN_PORT)
    if found and valid_port(found[1].group(1)):
        port = resolved(int(found[1].group(1)), "source_code", f"{found[0]}: {found[1].group(0)}")
    else:
        port = llm_port(data) or resolved(8080, "default", "Common Go server port")

    has_go_sum = find_file(files, "go.sum") is not None

    return ResolverOutput(
        runtime="go",
        framework=unknown(),
        application_kind="server",
        package_manager=resolved("go modules", "configuration", "go.mod"),
        dependency_files=["go.mod"] + (["go.sum"] if has_go_sum else []),
        install_command=resolved("go mod download", "configuration", "go.mod"),
        build_command=resolved(
            f"CGO_ENABLED=0 go build -trimpath -ldflags='-s -w' -o /out/app {target}",
            "source_code" if main else "default",
            main[0] if main else "Root package assumed",
        ),
        build_output=resolved("/out/app", "default"),
        entrypoint=resolved(main[0], "source_code") if main else unknown(),
        start_command=resolved("/app/app", "default", "Compiled binary"),
        port=port,
    )
