// Maps backend graph stages to the five phases shown in the UI.

export const PHASES = [
  {
    key: "analyze",
    label: "Analyze",
    detail: "Scan files, detect languages and frameworks",
    stages: [
      "project_scanner",
      "content_extractor",
      "language_detector",
      "framework_detector",
      "static_analyzer",
    ],
  },
  {
    key: "understand",
    label: "Understand",
    detail: "LLM reads the code and configuration",
    stages: ["llm_analyzer"],
  },
  {
    key: "plan",
    label: "Plan",
    detail: "Resolve runtime, check gaps, choose strategy",
    stages: ["runtime_analyzer", "completeness_checker", "strategy_planner"],
  },
  {
    key: "build",
    label: "Build",
    detail: "Generate, build and test the image",
    stages: ["dockerfile_generator", "docker_build_validator", "build_evaluator"],
  },
  {
    key: "done",
    label: "Ready",
    detail: "Dockerfile verified",
    stages: ["final_output", "error_output"],
  },
];

const STAGE_LABELS = {
  project_scanner: "Scanning project files",
  content_extractor: "Reading source files",
  language_detector: "Detecting languages",
  framework_detector: "Detecting frameworks and dependencies",
  static_analyzer: "Finding entry points and build tools",
  llm_analyzer: "Understanding the project with the LLM",
  runtime_analyzer: "Resolving runtime and start command",
  completeness_checker: "Checking for missing information",
  strategy_planner: "Planning the image strategy",
  dockerfile_generator: "Writing the Dockerfile",
  docker_build_validator: "Building and testing the image",
  build_evaluator: "Evaluating the build",
  final_output: "Done",
  error_output: "Stopped",
};

export function stageLabel(stage) {
  if (!stage) return "Waiting to start";
  return STAGE_LABELS[stage] || stage.replaceAll("_", " ");
}

export function phaseIndexOf(stage) {
  return PHASES.findIndex((phase) => phase.stages.includes(stage));
}

export const FINAL_STATUSES = new Set(["completed", "failed", "interrupted"]);

/**
 * State of every phase: "done" | "active" | "failed" | "paused" | "pending".
 *
 * status: response of GET /status
 * failedStage: final_result.failed_stage, when known
 */
export function phaseStates(status, failedStage = null) {
  const states = PHASES.map(() => "pending");

  if (!status || status.status === "uploaded") return states;

  if (status.status === "completed") return states.map(() => "done");

  const upcoming = status.next_stages?.[0];
  const reference =
    status.status === "failed"
      ? failedStage || status.current_stage
      : upcoming || status.current_stage;

  let index = phaseIndexOf(reference);

  if (index < 0) index = 0;

  for (let i = 0; i < index; i += 1) states[i] = "done";

  if (status.status === "failed") states[index] = "failed";
  else if (status.status === "interrupted") states[index] = "paused";
  else states[index] = "active";

  return states;
}

/** Plain-language description of what the pipeline is doing. */
export function activityText(status) {
  if (!status) return "";

  switch (status.status) {
    case "uploaded":
      return "Uploaded — ready to analyze";
    case "completed":
      return "Dockerfile built and verified";
    case "failed":
      return "Stopped before a working Dockerfile was produced";
    case "interrupted":
      return `Interrupted before ${stageLabel(status.next_stages?.[0]).toLowerCase()}`;
    default:
      return `${stageLabel(status.next_stages?.[0] || status.current_stage)}…`;
  }
}

/** Critical gaps from the completeness report, for failed results. */
export function criticalGaps(result) {
  const items = result?.completeness_report?.items || [];
  return items
    .filter((item) => item.severity === "critical" && item.status === "missing")
    .map((item) => item.message);
}
