# Agent benchmark

24 real open-source applications (RealWorld backends), selected by a fixed GitHub search rule on 2026-11-12.

## Headline

| Metric | v1 (baseline) | v2 (after fixes) |
|---|---|---|
| Success on first attempt (template) | 8 (33%) | **11 (46%)** |
| **Success after self-repair** (≤ 3 attempts) | 11 (46%) | **16 (67%)** |
| Fixed by self-repair | 3 of 12 retried (25%) | **5 of 10 retried (50%)** |
| Reached a Docker build | 20 (83%) | **23 (96%)** |
| Stopped before building (unsupported / not enough information) | 4 | **1** |
| LLM analysis succeeded | 10 (42%) | **23 (96%)** |
| Successful containers that kept running | 3 of 11 | **6 of 16** |
| Successful containers that exited (no database / env vars in sandbox) | 8 of 11 | **10 of 16** |
| Median time per built project | 106 s | **68 s** |
| Mean LLM tokens per project | 12,406 | **10,240** |

## By stack

| Stack | Projects | First attempt | After self-repair | v1 after self-repair |
|---|---|---|---|---|
| python | 8 | 3 (38%) | 6 (75%) | 3 (38%) |
| express | 8 | 4 (50%) | 5 (62%) | 5 (62%) |
| spring_boot | 8 | 4 (50%) | 5 (62%) | 3 (38%) |

## Build failure categories (all failed attempts, v2)

- compilation: 8
- dependency_install: 7
- unknown: 4
- missing_file: 1
- runtime_startup: 1
- toolchain_mismatch: 1

## Per project (v2)

| Stack | Repository | Outcome | Attempts | Detected | Time | Tokens |
|---|---|---|---|---|---|---|
| python | [slimovich/Realworld-fastapi-gino-template](https://github.com/slimovich/Realworld-fastapi-gino-template) | success | ✗ dependency_install → ✓ | FastAPI · python | 152 s | 11,249 |
| python | [xiaozl/fastapi-realworld-example-app-mysql](https://github.com/xiaozl/fastapi-realworld-example-app-mysql) | failed | ✗ unknown → ✗ unknown → ✗ unknown | FastAPI · python | 92 s | 17,508 |
| python | [art049/fastapi-odmantic-realworld-example](https://github.com/art049/fastapi-odmantic-realworld-example) | success | ✓ | FastAPI · python | 14 s | 6,641 |
| python | [borys25ol/fastapi-realworld-backend](https://github.com/borys25ol/fastapi-realworld-backend) | success | ✓ | FastAPI · python | 68 s | 8,383 |
| python | [adr1enbe4udou1n/fastapi-realworld-example-app](https://github.com/adr1enbe4udou1n/fastapi-realworld-example-app) | success | ✓ | FastAPI · python | 16 s | 8,048 |
| python | [DataDog/flask-realworld-example-app](https://github.com/DataDog/flask-realworld-example-app) | success | ✗ dependency_install → ✓ | Flask · python | 108 s | 11,389 |
| python | [c4ffein/realworld-django-ninja](https://github.com/c4ffein/realworld-django-ninja) | success | ✗ dependency_install → ✓ | Django · python | 109 s | 11,711 |
| python | [wwj718/realworld_django](https://github.com/wwj718/realworld_django) | failed | ✗ unknown → ✗ missing_file → ✗ dependency_install | Django · python | 127 s | 16,433 |
| express | [gothinkster/node-express-realworld-example-app](https://github.com/gothinkster/node-express-realworld-example-app) | success | ✓ | Express · node_build | 58 s | 6,631 |
| express | [skopekreep/typescript-node-express-realworld-example-app](https://github.com/skopekreep/typescript-node-express-realworld-example-app) | failed | ✗ compilation → ✗ compilation → ✗ compilation | Express · node_build | 90 s | 17,726 |
| express | [TonyMckes/conduit-realworld-example-app](https://github.com/TonyMckes/conduit-realworld-example-app) | success | ✓ | Express · node | 23 s | 6,957 |
| express | [tanem/express-bookshelf-realworld-example-app](https://github.com/tanem/express-bookshelf-realworld-example-app) | success | ✓ | Express · node | 21 s | 5,648 |
| express | [Varun-Hegde/Conduit_NodeJS](https://github.com/Varun-Hegde/Conduit_NodeJS) | success | ✓ | Express · node | 16 s | 7,042 |
| express | [winterrrrrff/realWorld-server](https://github.com/winterrrrrff/realWorld-server) | success | ✗ runtime_startup → ✓ | Express · node | 29 s | 9,047 |
| express | [DarkMage108/DarkMage108-node-express-sequelize-nextjs-realworld-example-app-Alternate-Conduit-App](https://github.com/DarkMage108/DarkMage108-node-express-sequelize-nextjs-realworld-example-app-Alternate-Conduit-App) | failed | completeness_checker | Next.js | 7 s | 7,435 |
| express | [jacobstern/typescript-handlebars-realworld](https://github.com/jacobstern/typescript-handlebars-realworld) | failed | ✗ dependency_install → ✗ dependency_install → ✗ dependency_install | Express · node_build | 103 s | 13,623 |
| spring_boot | [gothinkster/spring-boot-realworld-example-app](https://github.com/gothinkster/spring-boot-realworld-example-app) | success | ✓ | Spring Boot · java_gradle | 59 s | 7,156 |
| spring_boot | [raeperd/realworld-springboot-java](https://github.com/raeperd/realworld-springboot-java) | success | ✓ | Spring Boot · java_gradle | 16 s | 6,692 |
| spring_boot | [1chz/realworld-java21-springboot3](https://github.com/1chz/realworld-java21-springboot3) | success | ✓ | Spring Boot · java_gradle | 75 s | 7,030 |
| spring_boot | [borovikovd/realworld-backend-spring-ddd](https://github.com/borovikovd/realworld-backend-spring-ddd) | failed | ✗ compilation → ✗ compilation → ✗ compilation | Spring Boot · java_maven | 176 s | 23,579 |
| spring_boot | [a-mountain/realworld-spring-webflux](https://github.com/a-mountain/realworld-spring-webflux) | success | ✗ toolchain_mismatch → ✓ | Spring Boot · java_gradle | 121 s | 13,768 |
| spring_boot | [alexey-lapin/realworld-backend-spring](https://github.com/alexey-lapin/realworld-backend-spring) | failed | ✗ compilation | Spring Boot · java_gradle | 148 s | 7,262 |
| spring_boot | [gabrielgua/realworld-springboot](https://github.com/gabrielgua/realworld-springboot) | success | ✓ | Spring Boot · java_maven | 16 s | 7,093 |
| spring_boot | [sivaprasadreddy/spring-realworld-conduit-api](https://github.com/sivaprasadreddy/spring-realworld-conduit-api) | failed | ✗ compilation | Spring Boot · java_maven | 33 s | 7,697 |

## Why projects failed (v2)

- **xiaozl/fastapi-realworld-example-app-mysql**: The application could not be containerized with the available information after 3 build attempts. Last error (unknown): ERROR: failed to build: failed to solve: process "/bin/sh -c apt-get update     && apt-get install -y --no-install-recommends         default-libmysqlclient-dev         gcc         pkg-config         python3-distutils     && rm -rf /var/lib/apt/lists/*" did not complete successfully: exit code: 100 — ERROR: failed to build: failed to solve: process "/bin/sh -c apt-get update     && apt-get install -y --no-install-recommends         default-libmysqlclient-dev         gcc         pkg-config         python3-distutils     && rm -rf /var/lib/apt/lists/*" did not complete successfully: exit code: 100
- **wwj718/realworld_django**: The application could not be containerized with the available information after 3 build attempts. Last error (dependency_install): error: subprocess-exited-with-error — error: subprocess-exited-with-error
- **skopekreep/typescript-node-express-realworld-example-app**: The application could not be containerized with the available information after 3 build attempts. Last error (compilation): 1.923 src/utilities/logger.ts(4,23): error TS2305: Module '"./secrets"' has no exported member 'LOG_DIRECTORY'. — 1.923 src/utilities/logger.ts(4,23): error TS2305: Module '"./secrets"' has no exported member 'LOG_DIRECTORY'.
- **DarkMage108/DarkMage108-node-express-sequelize-nextjs-realworld-example-app-Alternate-Conduit-App**: Cannot generate a reliable Dockerfile; missing: Next.js projects are not supported; supported: Python, Express, Spring Boot
- **jacobstern/typescript-handlebars-realworld**: The application could not be containerized with the available information after 3 build attempts. Last error (dependency_install): 22.92 node-pre-gyp ERR! not ok — 22.92 node-pre-gyp ERR! not ok
- **borovikovd/realworld-backend-spring-ddd**: The application could not be containerized with the available information after 3 build attempts. Last error (compilation): [ERROR] COMPILATION ERROR : — [ERROR] COMPILATION ERROR :
- **alexey-lapin/realworld-backend-spring**: Dockerfile repair failed: LLM request exceeds the provider token limit — FAILURE: Build failed with an exception.
- **sivaprasadreddy/spring-realworld-conduit-api**: Dockerfile repair failed: LLM request exceeds the provider token limit — [INFO] BUILD FAILURE

## Changes between v1 and v2

- LLM context budget now covers the whole prompt (metadata, summary), compact JSON, one more fallback step: requests fit an 8k tokens/min limit
- Spring Boot detected from Gradle version catalogs, the Spring Boot plugin id and Maven's spring-boot-starter-parent; multi-module builds merge module manifests
- Executable Spring Boot JAR (BOOT-INF/) selected in multi-module builds
- FastAPI factory pattern (app = create_app(), or --factory)
- Poetry: regenerate a stale or missing lock before install
- pip: follow -r / -c includes (requirements/*.txt)
- Node: build tools for native modules (node-gyp)
- Evaluator attaches known-fix hints for recognised errors to the repair prompt
- Rate limits waited out using the provider's retry-after; requests larger than the token limit shrink the context immediately
- Open version ranges (e.g. python ^3.8, node >=18) use the documented default when allowed instead of the newest release
- Apps under src/ with flat imports start from their directory (--app-dir / --chdir)

All changes are general (no repository-specific rules). They were found by reading v1's real build logs; v2 re-ran the same 24 repositories.

Found during v2 and fixed afterwards (not reflected in the v2 numbers):

- LLM-suggested OS packages are no longer installed in the first attempt (they were often outdated names from old READMEs); they are offered to the repair step only
- The repair prompt shrinks (file list, log excerpt) when it exceeds the token limit; two large Spring projects in v2 never received a repair because of this

## Method

- **Selection:** RealWorld ("Conduit") backends: independent applications implementing the same API spec. GitHub search `realworld <framework> in:name,description stars:>=3 size:<5000 archived:false fork:false language:<language>`, sorted by stars; first N per framework (FastAPI 5, Flask 1, Django 2, Express 8, Spring 8). No manual filtering.
- **Pinned:** each repository was cloned at the commit recorded in `results.jsonl`.
- **Settings:** application defaults: `openai/gpt-oss-120b` on Groq (free tier, 8,000 tokens/min), 3 build attempts, 900 s build timeout. Projects ran one at a time with a pause between them for the token rate limit (20 s in v1, 45 s in v2).
- **Success** = the image built, passed image checks (non-root user, command present) and the container started in a sandbox with no network. Containers that exited only because databases or required environment variables were unavailable count as success and are reported separately above.
- **First attempt** is the deterministic template; attempts 2–3 are LLM repairs driven by the real build log.
- Tokens are measured from provider usage metadata (input + output).
- v1 note: the laptop suspended during one project in v1; its outcome was unaffected.

Reproduce: `python scripts/benchmark.py run && python scripts/benchmark.py report`.
