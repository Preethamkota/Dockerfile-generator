
import operator
from typing import Annotated, Any, TypedDict


class PipelineState(TypedDict, total=False):
    """
    LangGraph state for one project execution (one thread_id).

    Each node returns a partial update. "attempts" and "errors" are
    append-only: node updates are concatenated, never replaced.
    """

    # Execution identity
    project_id: str
    project_root: str
    project_name: str

    # "running" | "completed" | "failed"
    status: str
    current_stage: str

    # Scanner / extractor
    selected_files: list[str]
    file_contents: dict[str, str]
    extraction_summary: dict[str, Any]

    # Analysis
    language_analysis: dict[str, Any]
    framework_analysis: dict[str, Any]
    static_analysis: dict[str, Any]
    project_understanding: dict[str, Any] | None
    llm_analysis_metadata: dict[str, Any]
    runtime_config: dict[str, Any]
    completeness_report: dict[str, Any]
    build_strategy: dict[str, Any]

    # Generation and build loop
    attempt_number: int
    dockerfile: str
    dockerignore: str
    current_generation: dict[str, Any]
    build_result: dict[str, Any]
    build_decision: str
    attempts: Annotated[list[dict[str, Any]], operator.add]

    # Outcome
    errors: Annotated[list[dict[str, Any]], operator.add]
    final_result: dict[str, Any]
