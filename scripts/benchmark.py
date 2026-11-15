
"""
Benchmark the agent on real open-source applications.

    python scripts/benchmark.py select   # pick repositories by a fixed rule
    python scripts/benchmark.py run      # run the full pipeline on each
    python scripts/benchmark.py report   # write benchmark/REPORT.md

Uses the real Groq LLM and the local Docker daemon with default settings
(in-memory checkpoints). Results are appended to
benchmark/results.jsonl after every project, so a run can be resumed.
"""

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

BENCH = ROOT / "benchmark"
REPOS_FILE = BENCH / "repos.json"
RESULTS_FILE = BENCH / "results.jsonl"
REPORT_FILE = BENCH / "REPORT.md"

# Selection rule: RealWorld ("Conduit") backend implementations, i.e.
# independent applications implementing the same API specification.
# GitHub search, sorted by stars, first N results per query.
SELECTION = [
    # stack, framework query, languages, count
    ("python", "fastapi", ["Python"], 5),
    ("python", "flask", ["Python"], 1),
    ("python", "django", ["Python"], 2),
    ("express", "express", ["JavaScript", "TypeScript"], 8),
    ("spring_boot", "spring", ["Java"], 8),
]

QUALIFIERS = "in:name,description stars:>=3 size:<5000 archived:false fork:false"


# ----------------------------------------------------------------------
# select
# ----------------------------------------------------------------------

def search(framework: str, language: str) -> list[dict]:

    query = f"realworld {framework} {QUALIFIERS} language:{language}"

    output = subprocess.run(
        [
            "gh", "api", "-X", "GET", "search/repositories",
            "-f", f"q={query}", "-f", "sort=stars", "-f", "per_page=30",
        ],
        check=True, capture_output=True, text=True,
    ).stdout

    return json.loads(output)["items"]


def select() -> None:

    chosen = []
    seen = set()

    for stack, framework, languages, count in SELECTION:

        candidates = []
        for language in languages:
            candidates += search(framework, language)
            time.sleep(2)

        candidates.sort(key=lambda item: item["stargazers_count"], reverse=True)

        taken = 0
        for item in candidates:
            if item["full_name"] in seen:
                continue
            seen.add(item["full_name"])
            chosen.append({
                "stack": stack,
                "query": framework,
                "repo": item["full_name"],
                "url": item["html_url"],
                "stars": item["stargazers_count"],
                "size_kb": item["size"],
                "language": item["language"],
                "pushed_at": item["pushed_at"],
            })
            taken += 1
            if taken == count:
                break

    BENCH.mkdir(exist_ok=True)
    REPOS_FILE.write_text(json.dumps({
        "selected_at": datetime.now(timezone.utc).isoformat(),
        "rule": {
            "source": "GitHub repository search, sorted by stars",
            "query": f"realworld <framework> {QUALIFIERS} language:<language>",
            "per_query": [
                {"stack": s, "framework": f, "languages": l, "count": c}
                for s, f, l, c in SELECTION
            ],
        },
        "repos": chosen,
    }, indent=2))

    print(f"Selected {len(chosen)} repositories -> {REPOS_FILE.relative_to(ROOT)}")
    for item in chosen:
        print(f"  {item['stack']:<12} {item['stars']:>5}*  {item['repo']}")


# ----------------------------------------------------------------------
# run
# ----------------------------------------------------------------------

def clone(url: str, destination: Path) -> str:

    subprocess.run(
        ["git", "clone", "--quiet", "--depth", "1", url, str(destination)],
        check=True, capture_output=True, text=True, timeout=300,
    )

    return subprocess.run(
        ["git", "-C", str(destination), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def summarize(values: dict, repo: dict, sha: str, seconds: float, usage: dict) -> dict:

    attempts = values.get("attempts") or []
    final = values.get("final_result") or {}
    runtime = values.get("runtime_config") or {}
    strategy = values.get("build_strategy") or {}
    llm_meta = values.get("llm_analysis_metadata") or {}

    def value(key):
        item = runtime.get(key) or {}
        return item.get("value") if isinstance(item, dict) else item

    tokens = {"input": 0, "output": 0, "total": 0}
    for model_usage in usage.values():
        tokens["input"] += model_usage.get("input_tokens", 0)
        tokens["output"] += model_usage.get("output_tokens", 0)
        tokens["total"] += model_usage.get("total_tokens", 0)

    return {
        **{key: repo[key] for key in ("stack", "repo", "url", "stars")},
        "commit": sha,
        "outcome": final.get("status", "crash"),
        "first_attempt_success": bool(attempts) and attempts[0]["status"] == "success",
        "attempts": [
            {
                "number": attempt["attempt_number"],
                "status": attempt["status"],
                "generated_by": attempt.get("generated_by"),
                "category": (attempt.get("error_analysis") or {}).get("category"),
                "summary": ((attempt.get("error_analysis") or {}).get("summary") or "")[:300],
                "duration_seconds": attempt.get("duration_seconds"),
                "smoke_test": (attempt.get("smoke_test") or {}).get("status"),
            }
            for attempt in attempts
        ],
        "failed_stage": final.get("failed_stage"),
        "reason": (final.get("reason") or "")[:500],
        "llm_analysis_ok": values.get("project_understanding") is not None,
        "llm_context_chars": llm_meta.get("context_budget_chars"),
        "detected": {
            "app_root": runtime.get("app_root"),
            "framework": value("framework"),
            "runtime_version": value("runtime_version"),
            "package_manager": value("package_manager"),
            "start_command": value("start_command"),
            "start_command_source": (runtime.get("start_command") or {}).get("source"),
            "strategy": strategy.get("strategy_name"),
        },
        "llm_errors": sorted({
            error.get("error_type") for error in values.get("errors") or []
            if error.get("error_type", "").startswith("LLM")
        }),
        "warnings": final.get("warnings", []),
        "seconds": round(seconds, 1),
        "tokens": tokens,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }


class keep_awake:
    """
    Block system sleep while projects are being built, so a suspend cannot
    interrupt a build. Released while waiting for LLM quota.
    """

    def __enter__(self):
        self.process = None
        if shutil.which("systemd-inhibit"):
            self.process = subprocess.Popen(
                [
                    "systemd-inhibit", "--what=sleep:handle-lid-switch",
                    "--who=dfgen-benchmark", "--mode=block",
                    # Tied to this process: released even if it is killed.
                    "--why=Benchmark building a project",
                    "tail", f"--pid={os.getpid()}", "-f", "/dev/null",
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        return self

    def __exit__(self, *exc):
        if self.process:
            self.process.terminate()
            self.process.wait(timeout=10)


def run_until_done(limit, pause, only, wait_minutes: int | None) -> None:
    """Run; when the LLM quota is exhausted, wait and resume until done."""

    while True:
        with keep_awake():
            finished = run(limit, pause, only)

        if finished or wait_minutes is None:
            break

        resume_at = datetime.now() + timedelta(minutes=wait_minutes)
        print(f"Waiting for LLM quota; retrying at {resume_at:%H:%M}", flush=True)
        time.sleep(wait_minutes * 60)

    repos = json.loads(REPOS_FILE.read_text())["repos"]
    if RESULTS_FILE.exists() and len(load(RESULTS_FILE)) >= len(repos):
        report()


def run(limit: int | None, pause: int, only: str | None) -> bool:
    """Returns False if stopped early because the LLM quota ran out."""

    from langchain_core.callbacks import get_usage_metadata_callback
    from langgraph.checkpoint.memory import InMemorySaver

    from app.core.config import get_settings
    from app.core.logging import configure_logging
    from app.workflows import (
        PipelineDependencies,
        compile_pipeline,
        initial_state,
        run_config,
    )

    settings = get_settings().model_copy(update={"PERSISTENCE_BACKEND": "memory"})
    configure_logging("WARNING")

    repos = json.loads(REPOS_FILE.read_text())["repos"]
    done = set()

    if RESULTS_FILE.exists():
        done = {json.loads(line)["repo"] for line in RESULTS_FILE.read_text().splitlines() if line}

    pending = [
        repo for repo in repos
        if repo["repo"] not in done and (only is None or only in repo["repo"])
    ][:limit]

    print(f"{len(done)} done, {len(pending)} to run", flush=True)

    graph = compile_pipeline(PipelineDependencies(settings=settings), InMemorySaver())
    workdir = Path(tempfile.mkdtemp(prefix="dfgen-bench-"))

    try:
        for index, repo in enumerate(pending, 1):

            target = workdir / repo["repo"].replace("/", "__")
            started = time.monotonic()
            print(f"[{index}/{len(pending)}] {repo['repo']} ...", end=" ", flush=True)

            try:
                sha = clone(repo["url"], target)
            except subprocess.SubprocessError as error:
                record = {
                    **{key: repo[key] for key in ("stack", "repo", "url", "stars")},
                    "outcome": "clone_failed", "reason": str(error)[:300],
                    "attempts": [], "first_attempt_success": False,
                    "seconds": 0, "tokens": {"input": 0, "output": 0, "total": 0},
                }
            else:
                with get_usage_metadata_callback() as usage:
                    try:
                        values = graph.invoke(
                            initial_state(uuid.uuid4().hex[:12], str(target), repo["repo"]),
                            run_config(uuid.uuid4().hex),
                        )
                    except Exception as error:  # noqa: BLE001 - recorded as a crash
                        values = {"final_result": {"status": "crash", "reason": f"{type(error).__name__}: {error}"}}

                record = summarize(values, repo, sha, time.monotonic() - started, usage.usage_metadata)

                # Out of LLM quota even after waiting: do not record a
                # degraded result; stop so the run can be resumed later.
                if "LLMRateLimitError" in record.get("llm_errors", []):
                    print(
                        "LLM quota exhausted - not recorded. Resume later with "
                        "the same command.",
                        flush=True,
                    )
                    shutil.rmtree(target, ignore_errors=True)
                    return False

            with RESULTS_FILE.open("a") as handle:
                handle.write(json.dumps(record) + "\n")

            print(
                f"{record['outcome']} · attempts={len(record['attempts'])} · "
                f"{record['seconds']}s · tokens={record['tokens']['total']}",
                flush=True,
            )

            shutil.rmtree(target, ignore_errors=True)

            if index < len(pending):
                time.sleep(pause)

    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    return True


# ----------------------------------------------------------------------
# report
# ----------------------------------------------------------------------

def pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "—"


V1_RESULTS = BENCH / "v1" / "results.jsonl"

CHANGES_V1_TO_V2 = [
    "LLM context budget now covers the whole prompt (metadata, summary), "
    "compact JSON, one more fallback step: requests fit an 8k tokens/min limit",
    "Spring Boot detected from Gradle version catalogs, the Spring Boot plugin id "
    "and Maven's spring-boot-starter-parent; multi-module builds merge module manifests",
    "Executable Spring Boot JAR (BOOT-INF/) selected in multi-module builds",
    "FastAPI factory pattern (app = create_app(), or --factory)",
    "Poetry: regenerate a stale or missing lock before install",
    "pip: follow -r / -c includes (requirements/*.txt)",
    "Node: build tools for native modules (node-gyp)",
    "Evaluator attaches known-fix hints for recognised errors to the repair prompt",
    "Rate limits waited out using the provider's retry-after; requests larger than "
    "the token limit shrink the context immediately",
    "Open version ranges (e.g. python ^3.8, node >=18) use the documented default "
    "when allowed instead of the newest release",
    "Apps under src/ with flat imports start from their directory (--app-dir / --chdir)",
]

# Found while running v2; not part of the v2 numbers.
CHANGES_AFTER_V2 = [
    "LLM-suggested OS packages are no longer installed in the first attempt "
    "(they were often outdated names from old READMEs); they are offered to "
    "the repair step only",
    "The repair prompt shrinks (file list, log excerpt) when it exceeds the token "
    "limit; two large Spring projects in v2 never received a repair because of this",
]


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def metrics(results: list[dict]) -> dict:

    built = [r for r in results if r["attempts"]]
    final = [r for r in results if r["outcome"] == "success"]
    retried = [
        r for r in built
        if r["attempts"][0]["status"] == "failed" and len(r["attempts"]) > 1
    ]
    seconds = [r["seconds"] for r in built]
    tokens = [r["tokens"]["total"] for r in results if r["tokens"]["total"]]
    smoke = Counter(r["attempts"][-1].get("smoke_test") for r in final)

    return {
        "total": len(results),
        "built": len(built),
        "first": sum(r["first_attempt_success"] for r in results),
        "final": len(final),
        "repaired": sum(len(r["attempts"]) > 1 for r in final),
        "retried": len(retried),
        "rejected": sum(1 for r in results if not r["attempts"] and r["outcome"] == "failed"),
        "llm_ok": sum(bool(r.get("llm_analysis_ok")) for r in results),
        "running": smoke.get("running", 0),
        "exited": smoke.get("exited_error", 0) + smoke.get("exited_ok", 0),
        "median_seconds": statistics.median(seconds) if seconds else None,
        "mean_tokens": statistics.mean(tokens) if tokens else None,
    }


def report() -> None:

    meta = json.loads(REPOS_FILE.read_text())
    results = load(RESULTS_FILE)
    baseline = load(V1_RESULTS) if V1_RESULTS.exists() else None

    now = metrics(results)
    before = metrics(baseline) if baseline else None
    total = now["total"]

    def row(label, key, fmt=lambda m, k: f"{m[k]} ({pct(m[k], m['total'])})"):
        if before:
            return f"| {label} | {fmt(before, key)} | **{fmt(now, key)}** |"
        return f"| {label} | **{fmt(now, key)}** |"

    lines = [
        "# Agent benchmark",
        "",
        f"{total} real open-source applications (RealWorld backends), "
        f"selected by a fixed GitHub search rule on {meta['selected_at'][:10]}.",
        "",
        "## Headline",
        "",
        "| Metric | v1 (baseline) | v2 (after fixes) |" if before else "| Metric | Result |",
        "|---|---|---|" if before else "|---|---|",
        row("Success on first attempt (template)", "first"),
        row("**Success after self-repair** (≤ 3 attempts)", "final"),
        row(
            "Fixed by self-repair",
            "repaired",
            lambda m, k: f"{m[k]} of {m['retried']} retried ({pct(m[k], m['retried'])})",
        ),
        row("Reached a Docker build", "built"),
        row("Stopped before building (unsupported / not enough information)", "rejected",
            lambda m, k: str(m[k])),
        row("LLM analysis succeeded", "llm_ok"),
        row("Successful containers that kept running", "running",
            lambda m, k: f"{m[k]} of {m['final']}"),
        row("Successful containers that exited (no database / env vars in sandbox)", "exited",
            lambda m, k: f"{m[k]} of {m['final']}"),
        row("Median time per built project", "median_seconds",
            lambda m, k: f"{m[k]:.0f} s" if m[k] else "—"),
        row("Mean LLM tokens per project", "mean_tokens",
            lambda m, k: f"{m[k]:,.0f}" if m[k] else "—"),
        "",
        "## By stack",
        "",
        "| Stack | Projects | First attempt | After self-repair |"
        + (" v1 after self-repair |" if before else ""),
        "|---|---|---|---|" + ("---|" if before else ""),
    ]

    for stack in ("python", "express", "spring_boot"):
        subset = [r for r in results if r["stack"] == stack]
        if not subset:
            continue
        ok_first = sum(r["first_attempt_success"] for r in subset)
        ok_final = sum(r["outcome"] == "success" for r in subset)
        line = (
            f"| {stack} | {len(subset)} | {ok_first} ({pct(ok_first, len(subset))}) "
            f"| {ok_final} ({pct(ok_final, len(subset))}) |"
        )
        if before:
            old = [r for r in baseline if r["stack"] == stack]
            old_final = sum(r["outcome"] == "success" for r in old)
            line += f" {old_final} ({pct(old_final, len(old))}) |"
        lines.append(line)

    categories = Counter(
        attempt["category"]
        for r in results for attempt in r["attempts"]
        if attempt["status"] == "failed"
    )

    lines += ["", "## Build failure categories (all failed attempts, v2)", ""]
    lines += [
        f"- {category or 'unknown'}: {count}" for category, count in categories.most_common()
    ] or ["- none"]

    lines += [
        "",
        "## Per project (v2)",
        "",
        "| Stack | Repository | Outcome | Attempts | Detected | Time | Tokens |",
        "|---|---|---|---|---|---|---|",
    ]

    for r in results:
        trail = " → ".join(
            "✓" if a["status"] == "success" else f"✗ {a['category']}"
            for a in r["attempts"]
        ) or (r.get("failed_stage") or "—")
        detected = r.get("detected") or {}
        detected_text = " · ".join(
            str(part) for part in (detected.get("framework"), detected.get("strategy"))
            if part
        ) or "—"
        lines.append(
            f"| {r['stack']} | [{r['repo']}]({r['url']}) | {r['outcome']} | {trail} "
            f"| {detected_text} | {r['seconds']:.0f} s | {r['tokens']['total']:,} |"
        )

    failures = [r for r in results if r["outcome"] != "success"]

    if failures:
        lines += ["", "## Why projects failed (v2)", ""]
        for r in failures:
            last = r["attempts"][-1] if r["attempts"] else {}
            detail = last.get("summary") or r.get("reason") or "see attempts"
            lines.append(f"- **{r['repo']}**: {r.get('reason') or ''} {('— ' + detail) if last else ''}".strip())

    if before:
        lines += ["", "## Changes between v1 and v2", ""]
        lines += [f"- {change}" for change in CHANGES_V1_TO_V2]
        lines += [
            "",
            "All changes are general (no repository-specific rules). They were found "
            "by reading v1's real build logs; v2 re-ran the same 24 repositories.",
            "",
            "Found during v2 and fixed afterwards (not reflected in the v2 numbers):",
            "",
        ]
        lines += [f"- {change}" for change in CHANGES_AFTER_V2]

    lines += [
        "",
        "## Method",
        "",
        "- **Selection:** RealWorld (\"Conduit\") backends: independent applications "
        "implementing the same API spec. GitHub search "
        f"`{meta['rule']['query']}`, sorted by stars; first N per framework "
        "(FastAPI 5, Flask 1, Django 2, Express 8, Spring 8). No manual filtering.",
        "- **Pinned:** each repository was cloned at the commit recorded in `results.jsonl`.",
        "- **Settings:** application defaults: `openai/gpt-oss-120b` on Groq (free tier, "
        "8,000 tokens/min), 3 build attempts, 900 s build timeout. Projects ran one at a "
        "time with a pause between them for the token rate limit (20 s in v1, 45 s in v2).",
        "- **Success** = the image built, passed image checks (non-root user, command "
        "present) and the container started in a sandbox with no network. Containers "
        "that exited only because databases or required environment variables were "
        "unavailable count as success and are reported separately above.",
        "- **First attempt** is the deterministic template; attempts 2–3 are LLM repairs "
        "driven by the real build log.",
        "- Tokens are measured from provider usage metadata (input + output).",
        "- v1 note: the laptop suspended during one project in v1; its outcome was unaffected.",
        "",
        "Reproduce: `python scripts/benchmark.py run && python scripts/benchmark.py report`.",
    ]

    REPORT_FILE.write_text("\n".join(lines) + "\n")
    print(f"Wrote {REPORT_FILE.relative_to(ROOT)}")
    print("\n".join(lines[:20]))


def main() -> int:

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("select")
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--limit", type=int)
    run_parser.add_argument("--only", help="Run repositories whose name contains this text")
    run_parser.add_argument("--pause", type=int, default=20, help="Seconds between projects (token rate limits)")
    run_parser.add_argument(
        "--wait-for-quota", type=int, metavar="MINUTES",
        help="When the LLM quota runs out, wait this long and resume until done, then write the report",
    )
    sub.add_parser("report")
    args = parser.parse_args()

    if args.command == "select":
        select()
    elif args.command == "run":
        run_until_done(args.limit, args.pause, args.only, args.wait_for_quota)
    else:
        report()

    return 0


if __name__ == "__main__":
    sys.exit(main())
