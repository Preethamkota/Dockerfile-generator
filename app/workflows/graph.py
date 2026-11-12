
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.core.config import Settings, get_settings
from app.services.completeness_checker import make_completeness_checker_node
from app.services.docker_validator import (
    DockerExecutor,
    make_build_evaluator_node,
    make_docker_build_node,
    route_after_evaluation,
)
from app.services.dockerfile_generator import make_dockerfile_generator_node
from app.services.environment_analyzer import make_runtime_analyzer_node
from app.services.llm_analyzer import make_llm_analyzer_node
from app.services.strategy_planner import strategy_planner_node
from app.workflows.nodes import (
    content_extractor_node,
    error_output_node,
    final_output_node,
    framework_detector_node,
    language_detector_node,
    project_scanner_node,
    stage,
    static_analyzer_node,
)
from app.workflows.state import PipelineState


# Scanner -> analysis -> planning, in order. Each may fail fatally.
LINEAR_STAGES = [
    "project_scanner",
    "content_extractor",
    "language_detector",
    "framework_detector",
    "static_analyzer",
    "llm_analyzer",
    "runtime_analyzer",
    "completeness_checker",
    "strategy_planner",
    "dockerfile_generator",
    "docker_build_validator",
]

RECURSION_LIMIT = 60


@dataclass
class PipelineDependencies:
    """External services injected into the graph."""

    settings: Settings
    llm: BaseChatModel | None = None
    docker: DockerExecutor | None = None


def _continue_or_fail(next_stage: str):

    def route(state: dict) -> str:
        return "error_output" if state.get("status") == "failed" else next_stage

    route.__name__ = f"route_to_{next_stage}"

    return route


def build_graph(dependencies: PipelineDependencies) -> StateGraph:
    """Assemble the Dockerfile generation workflow."""

    settings = dependencies.settings
    docker = dependencies.docker or DockerExecutor(settings)

    nodes = {
        "project_scanner": project_scanner_node,
        "content_extractor": content_extractor_node,
        "language_detector": language_detector_node,
        "framework_detector": framework_detector_node,
        "static_analyzer": static_analyzer_node,
        "llm_analyzer": make_llm_analyzer_node(dependencies.llm, settings),
        "runtime_analyzer": make_runtime_analyzer_node(settings),
        "completeness_checker": make_completeness_checker_node(settings),
        "strategy_planner": strategy_planner_node,
        "dockerfile_generator": make_dockerfile_generator_node(dependencies.llm, settings),
        "docker_build_validator": make_docker_build_node(docker, settings),
        "build_evaluator": make_build_evaluator_node(settings),
        "final_output": final_output_node,
        "error_output": error_output_node,
    }

    graph = StateGraph(PipelineState)

    for name, node in nodes.items():
        graph.add_node(name, stage(name)(node))

    graph.add_edge(START, "project_scanner")

    for current, following in zip(LINEAR_STAGES, LINEAR_STAGES[1:]):
        graph.add_conditional_edges(
            current,
            _continue_or_fail(following),
            [following, "error_output"],
        )

    graph.add_edge("docker_build_validator", "build_evaluator")

    graph.add_conditional_edges(
        "build_evaluator",
        route_after_evaluation,
        ["final_output", "dockerfile_generator", "error_output"],
    )

    graph.add_edge("final_output", END)
    graph.add_edge("error_output", END)

    return graph


def compile_pipeline(
    dependencies: PipelineDependencies | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
):
    """Compile the workflow, optionally with a checkpointer."""

    dependencies = dependencies or PipelineDependencies(settings=get_settings())

    return build_graph(dependencies).compile(checkpointer=checkpointer)


def initial_state(
    project_id: str,
    project_root: str,
    project_name: str | None = None,
) -> dict[str, Any]:

    return {
        "project_id": project_id,
        "project_root": project_root,
        "project_name": project_name or project_id,
        "status": "running",
        "attempts": [],
        "errors": [],
    }


def run_config(thread_id: str) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": RECURSION_LIMIT,
    }
