
from app.services.static_analyzer.entrypoint import (
    detect_entrypoints
)

from app.services.static_analyzer.project_type import (
    detect_project_types
)

from app.services.static_analyzer.build_tools import (
    detect_build_tools
)

from app.services.static_analyzer.config_detector import (
    detect_configurations
)

from app.services.static_analyzer.docker_detector import (
    detect_docker_files
)

from app.services.static_analyzer.startup import (
    detect_startup_commands
)


def analyze_static_project(
    extractor_output: dict,
    framework_output: dict | None = None,
) -> dict:
    """
    Run all static analysis components and combine their results.

    Args:
        extractor_output: Output from Content Extractor.
        framework_output: Output from Framework Detector.

    Returns:
        Unified static project analysis.
    """

    if framework_output is None:
        framework_output = {}

    # 1. Detect application entry points
    entrypoint_result = detect_entrypoints(
        extractor_output
    )

    # 2. Detect project types
    project_type_result = detect_project_types(
        extractor_output,
        framework_output,
        entrypoint_result,
    )

    # 3. Detect build tools
    build_tool_result = detect_build_tools(
        extractor_output
    )

    # 4. Detect configuration files
    configuration_result = detect_configurations(
        extractor_output
    )

    # 5. Detect existing Docker files
    docker_result = detect_docker_files(
        extractor_output
    )

    # 6. Detect startup commands
    startup_result = detect_startup_commands(
        extractor_output,
        framework_output,
        entrypoint_result,
        build_tool_result,
    )

    # 7. Combine all results
    
    return {
        "entrypoints": entrypoint_result["entrypoints"],

        "project_types": project_type_result["project_types"],
        "project_type_evidence": project_type_result["evidence"],

        "build_tools": build_tool_result["build_tools"],
        "build_tool_evidence": build_tool_result["evidence"],

        **configuration_result,
        **docker_result,
        **startup_result,
    }

