# Architecture

The Dockerfile Generator is a LangGraph workflow made of small,
independently testable stages. Deterministic stages run first; the LLM
is used where semantic understanding is needed (project analysis) and
for repairing Dockerfiles after a failed build. Every stage is a plain
function `state -> partial state update`, so each can be unit-tested
without the graph.

## Workflow

```text
START
  │
  ▼
project_scanner ─► content_extractor ─► language_detector ─► framework_detector
                                                                   │
  ┌────────────────────────────────────────────────────────────────┘
  ▼
static_analyzer ─► llm_analyzer ─► runtime_analyzer ─► completeness_checker
                                                              │ insufficient ──► error_output
                                                              ▼
                                                       strategy_planner
                                                              │
                                                              ▼
                                         ┌──────────► dockerfile_generator   (attempt 1: template,
                                         │                    │               attempts 2–3: LLM repair)
                                         │                    ▼
                                         │           docker_build_validator  (isolated build,
                                         │                    │               image checks, smoke test)
                                         │                    ▼
                                         │             build_evaluator
                                         │      retry ┘   │ success   │ give up (3 attempts or
                                         └────────────    ▼           ▼  non-retryable error)
                                                    final_output   error_output
                                                          │           │
                                                          ▼           ▼
                                                         END         END
```

Every linear edge is conditional: a node that sets `status: "failed"`
routes straight to `error_output`. The LLM analyzer is the exception:
its failure is recorded in `errors` and the pipeline continues on
deterministic analysis alone.

## Stages

| Stage | Module | Reads | Writes |
|---|---|---|---|
| Project Scanner (+ file filter) | `services/project_scanner/scanner.py` | `project_root` | `selected_files` |
| Content Extractor | `services/project_scanner/extractor.py` | `selected_files` | `file_contents`, `extraction_summary` |
| Language Detector | `services/language_detector/` | `file_contents` | `language_analysis` |
| Framework / Package Detector | `services/framework_detector/` | `file_contents` | `framework_analysis` |
| Static Analyzer | `services/static_analyzer/` | contents, frameworks | `static_analysis` |
| LLM Analyzer | `services/llm_analyzer/` | all of the above | `project_understanding`, `llm_analysis_metadata` |
| Runtime & Environment Analyzer | `services/environment_analyzer/` | contents, static, LLM | `runtime_config` |
| Completeness Checker | `services/completeness_checker/` | `runtime_config` | `completeness_report` |
| Strategy Planner | `services/strategy_planner/` | `runtime_config` | `build_strategy` |
| Dockerfile Generator | `services/dockerfile_generator/` | strategy, attempts | `dockerfile`, `dockerignore`, `current_generation` |
| Docker Build Validator | `services/docker_validator/validator.py` | Dockerfile, project | `build_result` |
| Build Evaluator | `services/docker_validator/validator.py` | `build_result` | `attempts` (+1), `build_decision` |
| Final / Error Output | `workflows/nodes.py` | everything | `final_result`, `status` |

The graph state is `workflows/state.py:PipelineState`. `attempts` and
`errors` use an append reducer, so the attempt history is never
overwritten.

## LLM Analyzer

- **Context** (`context_builder.py`): files in scanner priority order
  (manifests → entry points → sources → tests/docs), 12,000 characters
  per file, 48,000 in total. Lock files are skipped, sensitive files
  (`.env`, keys, certificates, credentials) are never sent and secret
  values are redacted (`utils/redaction.py`).
- **Prompt** (`prompt.py`): analysis only, no Dockerfile; every finding
  carries a source (`source_code`, `configuration`, `static_analysis`,
  `inferred`, `unknown`). Project data is wrapped in `<project_data>`
  tags and treated as untrusted.
- **Validation** (`schema.py`, `infrastructure/llm.py`): Groq structured
  output into `ProjectAnalysis`. Invalid output is retried with the
  validation error fed back (`LLM_MAX_OUTPUT_ATTEMPTS`); rate limits and
  connection errors are retried by the Groq client (`LLM_MAX_RETRIES`).

## Runtime & Environment Analyzer

Resolves *how* the application runs. Each value is a `ResolvedValue`
with `source` and `confidence`; precedence is
**configuration / source code → static analysis → LLM → documented default**.

- `components.py` finds application roots (monorepos) and chooses the
  primary one: backends over frontends, **Node/Express over Java/Spring
  Boot** when both exist; others are listed in `other_components`.
- `resolvers/` has one module per runtime (Python, Node, Java, Go),
  registered in `resolvers/__init__.py:RESOLVERS`.
- `versions.py` reads `.python-version`, `requires-python`, `engines`,
  `.nvmrc`, `pom.xml`, Gradle toolchains and `go.mod`, clamps to versions
  with maintained images, else uses a default.
- `env_vars.py` and `services.py` detect environment variable names
  (never values), external services and required OS packages.

## Supported stacks

`environment_analyzer/stacks.py` maps runtime + framework to a stack
(`python`, `express`, `spring_boot`, and the disabled-by-default
`static_site`, `nextjs`, `node`, `java`, `go`). `SUPPORTED_STACKS`
controls the scope in two places: component selection prefers
in-scope components, and the completeness checker reports an
out-of-scope project as a critical gap.

## Completeness Checker

Classifies gaps as **critical** (blocks generation: unknown runtime,
unsupported runtime or stack, unknown start command, missing build for
a static site), **non-critical** (a documented default is used, or the operator
must supply something at run time) and **optional**.

## Strategy Planner and Dockerfile Generator

The planner (`strategy_planner/planner.py:STRATEGY_PLANNERS`) turns the
runtime configuration into a `BuildStrategy`: base images, single or
multi-stage, dependency layer caching, install/build/prune commands,
non-root user, port, non-secret environment and `.dockerignore`.

| Strategy | Builder | Runtime image | User |
|---|---|---|---|
| `python` | — | `python:<v>-slim` | `app` (uid 10001) |
| `node` | — | `node:<v>-slim` | `node` |
| `node_build` | `node:<v>-slim` | `node:<v>-slim` | `node` |
| `node_static_nginx` | `node:<v>-slim` | `nginxinc/nginx-unprivileged` | `nginx` |
| `java_maven` / `java_gradle` | Maven / Gradle JDK | `eclipse-temurin:<v>-jre` | `app` |
| `go` | `golang:<v>` | `gcr.io/distroless/static-debian12:nonroot` | `nonroot` |

The generator renders **attempt 1 from a deterministic template**
(`templates.py:RENDERERS`). **Attempts 2 and 3 are LLM repairs**: the
model receives the strategy, runtime summary, file list, previous
attempts and a redacted excerpt of the build log, and returns a
`GeneratedDockerfile`. All Dockerfiles go through `linter.py`; for LLM
output the linter runs inside Pydantic validation, so rule violations
are fed back to the model.

## Docker Build Validator

1. `context.py` copies the build context into a temporary directory,
   excluding symlinks, special files, VCS metadata, virtualenvs,
   `node_modules` and sensitive files; size and file-count limits apply.
2. `executor.py` runs `docker build` with a sanitized environment (no
   API keys or database URLs), a timeout, and no build args, secrets,
   SSH or host network.
3. The image is inspected (non-root user, CMD/ENTRYPOINT, exposed port).
4. A smoke test starts the container with `--network none`, memory /
   CPU / PID limits, `--cap-drop ALL` and `no-new-privileges`. Start-up
   failures caused by the image (missing module, missing executable)
   fail the attempt; failures caused by missing runtime configuration
   are warnings.
5. `evaluator.py` classifies failures (dependency install, missing file,
   base image, compilation, network, timeout, Docker unavailable, ...)
   and decides: success → output, retryable and attempts < 3 → repair,
   otherwise → error output.

## Persistence

`infrastructure/persistence.py` opens one PostgreSQL connection pool per
process and the LangGraph `PostgresSaver` on top of it; the checkpointer
is attached when the graph is compiled — nodes never touch the
database. Each execution has a unique `thread_id`, so state is stored
after every node and can be inspected (`get_state_history`) or resumed
(`invoke(None, config)`).

Project records (upload location, status, thread ids) are permanent
application data and live in a separate table, `dfgen_projects`
(`infrastructure/project_repository.py`).

`services/pipeline_runner.py` runs executions on a bounded thread pool.
If a node raises unexpectedly the project becomes `interrupted`; on
start-up, executions left `running` by a crashed process are marked
`interrupted`. `POST /projects/{id}/resume` continues from the last
checkpoint (`AUTO_RESUME_INTERRUPTED=true` resumes automatically).

## API

`app/main.py:create_app` wires persistence, repository, compiled graph,
runner and upload service in the FastAPI lifespan. Routes are in
`api/routes/project.py`; response models in `models/schemas.py`;
safe archive extraction in `utils/file_utils.py`.

## Frontend

`frontend/` is a React + JavaScript single-page app built with Vite and
served by FastAPI from `frontend/dist` (mounted after the API routes).
It uses only the public API: upload → analyze, then polls
`/status` while running, loads `/history` when an attempt finishes and
`/result` when the run ends. `src/lib/pipeline.js` maps graph stages to
the five phases shown in the UI. Hash routing (`#/projects/<id>`) keeps
project pages linkable without server-side routes.

## Extending

To support a new language:

1. Add manifest names to `environment_analyzer/components.py:MANIFEST_RUNTIMES`.
2. Add a resolver in `environment_analyzer/resolvers/` and register it.
3. Add version detection to `environment_analyzer/versions.py`.
4. Add a planner to `strategy_planner/planner.py:STRATEGY_PLANNERS`.
5. Add a template to `dockerfile_generator/templates.py:RENDERERS`.
6. Add the base image publisher to `linter.py:TRUSTED_IMAGE_PREFIXES` if it is not a Docker Official Image.
7. Map it to a stack in `environment_analyzer/stacks.py` and add the stack to `SUPPORTED_STACKS`.

New frameworks are added to `framework_detector/registry.py`.
