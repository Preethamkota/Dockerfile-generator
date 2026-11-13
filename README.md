# Dockerfile-generator

AI-powered service that analyzes an uploaded software project, generates
a Dockerfile for it, builds the image with Docker to prove it works, and
repairs the Dockerfile from real build errors using an LLM (at most
three attempts).

## Features

- Project scanning with safe file filtering and content extraction
- Deterministic detection of languages, frameworks, package managers,
  entry points, start commands, ports, environment variables and
  external services
- LLM project analysis (Groq) with validated structured output and
  fact-vs-assumption attribution
- Runtime resolution that prefers project facts over LLM guesses, with
  source and confidence for every value
- Completeness report (critical / non-critical / optional gaps)
- Build strategy planning: multi-stage builds, dependency layer caching,
  non-root users, minimal runtime images, `.dockerignore`
- Real Docker build, image validation and sandboxed smoke test
- Build error analysis and LLM-driven repair, max 3 attempts, full
  attempt history
- LangGraph orchestration with PostgreSQL checkpoints: inspect, recover
  and resume executions
- FastAPI with safe archive upload and background execution

## Architecture

![Self-correcting Dockerfile agent: 14 LangGraph nodes and 27 edges](docs/agent-graph.svg)

The diagram is generated from the compiled graph
(`python scripts/render_agent_graph.py --png`), and the script fails if
any node or edge is missing.

```text
Upload ─► Scanner ─► Extractor ─► Language ─► Framework ─► Static Analyzer
      ─► LLM Analyzer ─► Runtime Analyzer ─► Completeness ─► Strategy
      ─► Dockerfile Generator ─► Docker Build Validator ─► Build Evaluator
                 ▲                                             │
                 └──────── retry (attempts 2–3, LLM repair) ───┤
                                          success ─► Final Output
                                          give up ─► Error Output
```

Details, data flow and extension points: [docs/architecture.md](docs/architecture.md).

## Technology stack

Python 3.12+ (developed on 3.14), FastAPI, Pydantic, LangGraph,
LangChain + Groq, PostgreSQL (LangGraph `PostgresSaver`), Docker CLI,
pytest.

## Supported projects

Current scope (`SUPPORTED_STACKS`, default `["python","express","spring_boot"]`):

| Stack | Frameworks / kinds | Package managers | Verified with real Docker builds |
|---|---|---|---|
| `python` | FastAPI, Flask, Django, Streamlit, Gradio, scripts | pip, Poetry, Pipenv, uv | FastAPI (pip, uv), Flask + gunicorn (pip, Poetry, Pipenv), Django + gunicorn |
| `express` | Express, JavaScript or TypeScript (with a build step) | npm, Yarn, pnpm | npm, Yarn, pnpm, TypeScript multi-stage |
| `spring_boot` | Spring Boot | Maven, Gradle (with or without wrapper) | Maven, Gradle |

Projects outside the scope stop at the completeness check with
"… projects are not supported". Strategies for Go, static frontends
(React/Vue/Angular/Vite served by nginx), Next.js, other Node.js
servers and non-Spring Java are implemented but disabled; add
`go`, `static_site`, `nextjs`, `node` or `java` to `SUPPORTED_STACKS`
to enable them.

Monorepos: one application is containerized per run. Components of a
supported stack are preferred, backends over frontends, and an Express
backend over a Spring Boot backend. Other components are listed in the
result.

## Installation

Requirements: Python 3.12+, Docker Engine with BuildKit (Docker 23+),
PostgreSQL 14+ and a Groq API key.

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
cp .env.example .env
```

## Configuration

All settings are environment variables (or `.env`); see
[.env.example](.env.example). The most important:

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | — | Groq API key |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Model id (must support tool calling) |
| `SUPPORTED_STACKS` | `["python","express","spring_boot"]` | Accepted project stacks (JSON list) |
| `PERSISTENCE_BACKEND` | `postgres` | `postgres` or `memory` (dev only) |
| `DATABASE_URL` | — | PostgreSQL connection string |
| `STORAGE_DIR` | `storage` | Uploaded projects |
| `PIPELINE_WORKERS` | `2` | Concurrent executions |
| `MAX_BUILD_ATTEMPTS` | `3` | Build / repair attempts |
| `DOCKER_BUILD_TIMEOUT_SECONDS` | `900` | Per-build timeout |
| `DOCKER_SMOKE_TEST` | `true` | Start the built image briefly |
| `DOCKER_KEEP_IMAGES` | `false` | Keep built images after validation |
| `MAX_UPLOAD_MB` / `MAX_EXTRACTED_MB` | `50` / `200` | Upload limits |

### PostgreSQL

Use any PostgreSQL 14+ database, or the bundled development service
(listens on `127.0.0.1:5433`):

```bash
POSTGRES_PASSWORD=choose-a-password docker compose up -d postgres
```

Then set `DATABASE_URL=postgresql://dfgen:choose-a-password@localhost:5433/dfgen`.
Checkpoint tables and the `dfgen_projects` table are created on start-up.

### Groq

Create a key at console.groq.com and set `GROQ_API_KEY`. Without a key
the pipeline still runs on deterministic analysis, but Dockerfile repair
after a failed build is unavailable.

### Docker

The API process runs the `docker` CLI, so its user needs access to the
Docker daemon. See [Security considerations](#security-considerations).

## Running

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Interactive API docs: http://127.0.0.1:8000/docs

### Web interface

The React frontend lives in `frontend/` (React + JavaScript, built with
Vite). Build it once and FastAPI serves it at http://127.0.0.1:8000/ :

```bash
cd frontend && npm install && npm run build
```

For frontend development with hot reload (proxies the API to port 8000):

```bash
cd frontend && npm run dev
```

Then open http://127.0.0.1:5173/. Frontend unit tests: `npm test`.

Command-line run on a local directory (in-memory state):

```bash
python scripts/run_pipeline.py path/to/project --output out/
```

## API

All project routes are under `API_V1_PREFIX` (default `/api/v1`).

| Method | Path | Description |
|---|---|---|
| `POST` | `/projects/upload` | Multipart `file` (.zip / .tar.gz / .tgz) and optional `name`. `201` with `project_id` |
| `POST` | `/projects/{id}/analyze` | Start a new execution (new `thread_id`) in the background. `202` |
| `POST` | `/projects/{id}/resume` | Resume an interrupted execution from its last checkpoint. `202` |
| `GET` | `/projects/{id}/status` | Status, current stage, next stages, attempts used, errors |
| `GET` | `/projects/{id}/result` | Dockerfile, `.dockerignore`, summary, env vars, warnings, run instructions; or failure reason. `409` while running |
| `GET` | `/projects/{id}/history` | Every build attempt (Dockerfile, status, error analysis, duration, LLM correction, log tail) and checkpoints |
| `GET` | `/health` | Persistence backend and Docker availability |

Statuses: `uploaded`, `running`, `completed`, `failed`, `interrupted`.
Errors: `400` invalid/unsafe archive, `404` unknown project, `409`
conflicting state, `413` upload too large, `422` invalid input, `503`
database unavailable.

```bash
curl -F "file=@my-app.zip" http://127.0.0.1:8000/api/v1/projects/upload
```

```bash
curl -X POST http://127.0.0.1:8000/api/v1/projects/<project_id>/analyze
```

```bash
curl http://127.0.0.1:8000/api/v1/projects/<project_id>/result
```

## Testing

Unit tests mock Groq, Docker and PostgreSQL:

```bash
pytest
```

Integration tests build real images (network access needed) and use a
real database. With the compose database or any test database:

```bash
TEST_DATABASE_URL=postgresql://dfgen:choose-a-password@localhost:5433/dfgen pytest --integration
```

Live LLM check (uses your Groq quota):

```bash
python scripts/test_llm_analyzer_live.py path/to/project
```

## Security considerations

Docker builds execute instructions derived from untrusted project code
and LLM output. Controls in place:

- **No host secrets in builds**: the Docker CLI runs with an allowlisted
  environment (no API keys or database URLs); no build args, secret
  mounts, SSH forwarding or host networking are used.
- **Isolated build context**: a temporary copy of the project without
  symlinks, special files, `.env*`, keys, certificates, credential files,
  VCS data or virtualenvs; size and file-count limits; deleted afterwards.
- **Dockerfile linter** for every attempt: non-root final user,
  CMD/ENTRYPOINT required, base images only from Docker Official Images
  or trusted publishers, and no `curl | sh`, remote `ADD`,
  `--network=host`, `--security=insecure`, secret/SSH mounts, `sudo`,
  `chmod 777`, Docker socket or hardcoded secrets.
- **Smoke test sandbox**: `--network none`, memory/CPU/PID limits,
  `--cap-drop ALL`, `no-new-privileges`, never privileged, no volumes.
- **Timeouts and bounds**: build timeout, at most 3 attempts, bounded
  worker pool, bounded LLM retries.
- **Safe uploads**: size limits; rejection of absolute paths, path
  traversal, links, device files and zip bombs (size, file count and
  compression ratio); each project in its own directory.
- **LLM data handling**: sensitive files are never sent, secret values
  are redacted from sources and build logs, and project data and logs
  are delimited as untrusted input in prompts.

### Known limitations

- **A Docker build is not a complete sandbox.** `RUN` steps execute
  project-controlled commands with outbound network access (needed to
  install dependencies). Access to the Docker daemon is equivalent to
  root on the host. For production, run builds on a dedicated,
  disposable build host or rootless Docker / remote BuildKit instance,
  not on a machine with sensitive data.
- BuildKit builds are not CPU/memory-limited by this service (only the
  smoke test container is). Use a BuildKit instance with resource limits
  if needed.
- The API has no authentication or rate limiting; deploy it behind an
  authenticating gateway.
- Uploaded projects are kept in `STORAGE_DIR` until removed manually.
- One Dockerfile per run (the primary component of a monorepo).
- The smoke test runs without network and without required environment
  variables, so applications that exit when a database is unreachable
  are reported with a warning rather than as failures.
- Build attempts are not cancelled if the API process is killed; the
  `docker build` child may finish on its own, and the execution is
  marked `interrupted` and can be resumed.
