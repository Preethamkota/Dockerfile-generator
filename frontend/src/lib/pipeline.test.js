import { describe, expect, it } from "vitest";

import {
  PHASES,
  activityText,
  criticalGaps,
  phaseIndexOf,
  phaseStates,
  stageLabel,
} from "./pipeline.js";
import { errorCategoryLabel, formatBytes, formatDuration, timeAgo } from "./format.js";

describe("phases", () => {
  it("covers every backend stage exactly once", () => {
    const stages = PHASES.flatMap((phase) => phase.stages);
    expect(new Set(stages).size).toBe(stages.length);
    expect(stages).toContain("docker_build_validator");
    expect(phaseIndexOf("llm_analyzer")).toBe(1);
  });

  it("marks everything pending before analysis", () => {
    expect(phaseStates({ status: "uploaded" })).toEqual(Array(5).fill("pending"));
    expect(phaseStates(null)).toEqual(Array(5).fill("pending"));
  });

  it("uses the next stage while running", () => {
    const states = phaseStates({
      status: "running",
      current_stage: "strategy_planner",
      next_stages: ["dockerfile_generator"],
    });
    expect(states).toEqual(["done", "done", "done", "active", "pending"]);
  });

  it("marks the failed phase", () => {
    const states = phaseStates(
      { status: "failed", current_stage: "error_output", next_stages: [] },
      "completeness_checker",
    );
    expect(states).toEqual(["done", "done", "failed", "pending", "pending"]);
  });

  it("marks interrupted runs as paused", () => {
    const states = phaseStates({
      status: "interrupted",
      current_stage: "dockerfile_generator",
      next_stages: ["docker_build_validator"],
    });
    expect(states[3]).toBe("paused");
  });

  it("marks completed runs done", () => {
    expect(phaseStates({ status: "completed" })).toEqual(Array(5).fill("done"));
  });
});

describe("text", () => {
  it("describes stages", () => {
    expect(stageLabel("docker_build_validator")).toBe("Building and testing the image");
    expect(stageLabel("new_stage")).toBe("new stage");
    expect(stageLabel(null)).toBe("Waiting to start");
    expect(
      activityText({ status: "running", next_stages: ["llm_analyzer"] }),
    ).toBe("Understanding the project with the LLM…");
  });

  it("extracts critical gaps", () => {
    const result = {
      completeness_report: {
        items: [
          { severity: "critical", status: "missing", message: "Go projects are not supported" },
          { severity: "non_critical", status: "missing", message: "ignored" },
          { severity: "critical", status: "present", message: "ignored" },
        ],
      },
    };
    expect(criticalGaps(result)).toEqual(["Go projects are not supported"]);
    expect(criticalGaps(null)).toEqual([]);
  });

  it("formats values", () => {
    const now = Date.parse("2026-01-01T12:00:00Z");
    expect(timeAgo("2026-01-01T11:59:50Z", now)).toBe("just now");
    expect(timeAgo("2026-01-01T11:30:00Z", now)).toBe("30 min ago");
    expect(timeAgo("2026-01-01T09:00:00Z", now)).toBe("3 h ago");
    expect(formatDuration(0.4)).toBe("<1 s");
    expect(formatDuration(75)).toBe("1 min 15 s");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(errorCategoryLabel("dependency_install")).toBe("Dependency install failed");
  });
});
