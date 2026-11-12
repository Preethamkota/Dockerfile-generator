
"""
Run the full Dockerfile generation pipeline on a local directory.

Usage:
    python scripts/run_pipeline.py PROJECT_DIR [--output DIR]

Uses the real Groq LLM (GROQ_API_KEY) and the local Docker daemon.
State is kept in memory; use the API for persistent executions.
"""

import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.workflows import PipelineDependencies, compile_pipeline, initial_state, run_config


def main() -> int:

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--output", type=Path, help="Write Dockerfile and .dockerignore here")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)

    project = args.project_dir.resolve()
    graph = compile_pipeline(PipelineDependencies(settings=settings), InMemorySaver())

    values = graph.invoke(
        initial_state(uuid.uuid4().hex[:12], str(project), project.name),
        run_config(uuid.uuid4().hex),
    )

    result = values.get("final_result") or {}

    print("\n========== ATTEMPTS ==========")
    for attempt in values.get("attempts", []):
        analysis = attempt.get("error_analysis") or {}
        correction = attempt.get("correction") or {}
        print(
            f"#{attempt['attempt_number']} {attempt['status']:<7} "
            f"{attempt.get('generated_by')} {attempt.get('duration_seconds')}s "
            f"{analysis.get('category') or ''} {analysis.get('summary') or ''}"
        )
        if correction:
            print(f"   diagnosis: {correction.get('diagnosis')}")
            for change in correction.get("changes", []):
                print(f"   change: {change}")

    print("\n========== RESULT ==========")
    printable = {
        key: value for key, value in result.items()
        if key not in ("dockerfile", "dockerignore", "last_dockerfile", "completeness_report")
    }
    print(json.dumps(printable, indent=2, default=str))

    dockerfile = result.get("dockerfile") or result.get("last_dockerfile")

    if dockerfile:
        print("\n========== DOCKERFILE ==========")
        print(dockerfile)

    if args.output and result.get("status") == "success":
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "Dockerfile").write_text(result["dockerfile"])
        (args.output / ".dockerignore").write_text(result["dockerignore"])
        print(f"Written to {args.output}")

    return 0 if result.get("status") == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
