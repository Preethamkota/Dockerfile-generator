
from app.services.framework_detector.registry import FRAMEWORK_REGISTRY


CATEGORY_MAP = {
    "framework": "frameworks",
    "server": "servers",
    "library": "libraries",
    "ui_library": "ui_libraries",
    "language_tooling": "language_tooling",
    "build_tool": "build_tools",
    "testing": "testing_tools",
}


def classify_dependencies(dependency_output: dict) -> dict:
    """
    Classify extracted dependencies using the framework registry.

    Args:
        dependency_output:
            Output from extract_dependencies().

    Returns:
        Classified frameworks, libraries, servers,
        unknown dependencies and supporting evidence.
    """

    dependencies = dependency_output.get("dependencies", [])
    dependency_evidence = dependency_output.get("evidence", {})

    classified = {
        category: set()
        for category in CATEGORY_MAP.values()
    }

    unknown_dependencies = []
    evidence = {}

    for dependency in dependencies:

        normalized_dependency = dependency.strip().lower()

        metadata = FRAMEWORK_REGISTRY.get(
            normalized_dependency
        )

        if metadata is None:
            unknown_dependencies.append(dependency)
            continue

        category = metadata["category"]
        category_key = CATEGORY_MAP.get(category)

        # Ignore unsupported registry categories safely
        if category_key is None:
            unknown_dependencies.append(dependency)
            continue

        display_name = metadata["name"]

        classified[category_key].add(display_name)

        # Preserve evidence for the classified dependency
        evidence.setdefault(display_name, [])

        for item in dependency_evidence.get(dependency, []):

            if item not in evidence[display_name]:
                evidence[display_name].append(item)

    result = {
        category: sorted(names)
        for category, names in classified.items()
    }

    result["unknown_dependencies"] = sorted(
        set(unknown_dependencies)
    )

    result["evidence"] = evidence

    return result
