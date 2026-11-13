
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from app.services.environment_analyzer.stacks import stack_for
from app.services.framework_detector import analyze_dependencies


# Manifest filename -> runtime family
MANIFEST_RUNTIMES = {
    "package.json": "node",
    "requirements.txt": "python",
    "pyproject.toml": "python",
    "pipfile": "python",
    "setup.py": "python",
    "pom.xml": "java",
    "build.gradle": "java",
    "build.gradle.kts": "java",
    "go.mod": "go",
}

# Entry files that define a component even without a manifest.
ENTRY_RUNTIMES = {
    "main.py": "python",
    "app.py": "python",
    "manage.py": "python",
    "server.js": "node",
    "index.js": "node",
    "app.js": "node",
    "main.go": "go",
}

IGNORED_PARTS = {
    "test", "tests", "example", "examples", "sample", "samples",
    "docs", "fixtures", "node_modules", "dist", "build",
}

SERVER_FRAMEWORKS = [
    "Next.js", "NestJS", "Express", "Fastify", "Koa",
    "FastAPI", "Django", "Flask", "Streamlit", "Gradio",
    "Spring Boot", "Spring Framework",
]

FRONTEND_FRAMEWORKS = ["React", "Vue", "Angular", "Vite"]


@dataclass
class Component:
    """A directory containing one application."""

    root: str
    runtime: str
    manifests: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    framework_analysis: dict = field(default_factory=dict)

    @property
    def server_framework(self) -> str | None:
        return next(
            (name for name in SERVER_FRAMEWORKS if name in self.frameworks),
            None,
        )

    @property
    def frontend_framework(self) -> str | None:
        return next(
            (name for name in FRONTEND_FRAMEWORKS if name in self.frameworks),
            None,
        )

    @property
    def primary_framework(self) -> str | None:
        return self.server_framework or self.frontend_framework

    @property
    def stack(self) -> str | None:
        kind = (
            "static_site"
            if self.frontend_framework and not self.server_framework
            else None
        )
        return stack_for(self.runtime, self.primary_framework, kind)


def parent_dir(path: str) -> str:
    return str(PurePosixPath(path).parent)


def is_within(path: str, root: str) -> bool:
    return root == "." or path.startswith(root.rstrip("/") + "/")


def relative_to_root(path: str, root: str) -> str:
    if root == ".":
        return path
    return str(PurePosixPath(path).relative_to(root))


def component_contents(contents: dict, root: str) -> dict:
    """Files of a component, excluding nested components' node_modules."""

    return {
        path: content
        for path, content in contents.items()
        if is_within(path, root)
    }


def _is_ignored(path: str) -> bool:
    return any(
        part.lower() in IGNORED_PARTS
        for part in PurePosixPath(path).parts[:-1]
    )


def _is_requirements_file(relative: str) -> bool:
    """requirements*.txt at the root or any .txt in requirements/."""

    path = PurePosixPath(relative)

    if path.suffix != ".txt":
        return False

    if len(path.parts) == 1:
        return path.name.lower().startswith("requirements")

    return len(path.parts) == 2 and path.parts[0].lower() == "requirements"


def discover_components(contents: dict) -> list[Component]:
    """Find application roots from manifests and entry files."""

    components: dict[tuple[str, str], Component] = {}

    for path in contents:

        if _is_ignored(path):
            continue

        name = PurePosixPath(path).name.lower()
        runtime = MANIFEST_RUNTIMES.get(name)

        if runtime:
            component = components.setdefault(
                (parent_dir(path), runtime),
                Component(root=parent_dir(path), runtime=runtime),
            )
            component.manifests.append(path)

    # Entry files only create a component when no manifest of the
    # same runtime exists in that directory or above it.
    for path in contents:

        if _is_ignored(path):
            continue

        runtime = ENTRY_RUNTIMES.get(PurePosixPath(path).name.lower())

        if runtime is None:
            continue

        directory = parent_dir(path)

        covered = any(
            component.runtime == runtime
            and is_within(path, component.root)
            for component in components.values()
        )

        if not covered:
            components.setdefault(
                (directory, runtime),
                Component(root=directory, runtime=runtime),
            )

    # Java multi-module builds are built from the outermost manifest.
    java_roots = sorted(
        (c.root for c in components.values() if c.runtime == "java"),
        key=lambda root: (root != ".", len(PurePosixPath(root).parts)),
    )

    # Their manifests are merged so module dependencies (e.g. Spring Boot
    # starters declared only in a sub-module) are visible.
    for root in java_roots[1:]:
        outer = next(
            (
                candidate for candidate in java_roots
                if candidate != root and is_within(root + "/x", candidate)
                and (candidate, "java") in components
            ),
            None,
        )
        if outer is not None:
            nested = components.pop((root, "java"))
            components[(outer, "java")].manifests.extend(nested.manifests)

    # Gradle version catalogs belong to the build that contains them;
    # requirements-*.txt and requirements/*.txt belong to the Python app.
    for component in components.values():

        if component.runtime == "java":
            extra = [
                path for path in contents
                if PurePosixPath(path).name == "libs.versions.toml"
                and is_within(path, component.root)
            ]
        elif component.runtime == "python":
            extra = [
                path for path in contents
                if is_within(path, component.root)
                and _is_requirements_file(relative_to_root(path, component.root))
            ]
        else:
            extra = []

        component.manifests.extend(
            path for path in extra if path not in component.manifests
        )

    for component in components.values():
        analysis = analyze_dependencies({
            "contents": {
                path: contents[path]
                for path in component.manifests
            }
        })
        component.framework_analysis = analysis
        component.frameworks = analysis.get("frameworks", []) + [
            name
            for name in analysis.get("ui_libraries", [])
            + analysis.get("build_tools", [])
            if name in FRONTEND_FRAMEWORKS
        ]

    return sorted(
        components.values(),
        key=lambda component: (component.root, component.runtime),
    )


def _score(component: Component, entrypoints: list[dict]) -> tuple:

    score = 0

    if component.server_framework:
        score += 10
    elif component.frontend_framework:
        score += 4

    if any(
        is_within(item.get("file", ""), component.root)
        for item in entrypoints
    ):
        score += 3

    if component.manifests:
        score += 2

    if component.root == ".":
        score += 1

    depth = 0 if component.root == "." else len(PurePosixPath(component.root).parts)

    return (score, -depth)


def select_primary_component(
    components: list[Component],
    entrypoints: list[dict],
    supported_stacks: list[str] | None = None,
) -> Component | None:
    """
    Choose the component to containerize.

    Backend servers are preferred over frontends, components with
    manifests and entry points over bare directories, and shallower
    paths over deeper ones. Node (Express) backends are preferred over
    Java (Spring Boot) backends. When supported_stacks is given,
    components of supported stacks are preferred.
    """

    if not components:
        return None

    candidates = components

    if supported_stacks:
        in_scope = [
            item for item in components if item.stack in supported_stacks
        ]
        candidates = in_scope or components

    # Express-first: when a Node backend exists, Java backends are
    # reported as other components rather than containerized.
    has_node_server = any(
        item.runtime == "node" and item.server_framework
        for item in candidates
    )

    if has_node_server:
        candidates = [
            item for item in candidates
            if not (item.runtime == "java" and item.server_framework)
        ]

    return max(candidates, key=lambda item: _score(item, entrypoints))
