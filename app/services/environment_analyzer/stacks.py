
# Stack identifiers. A stack is the unit of support: SUPPORTED_STACKS in
# the settings decides which ones the pipeline will containerize.
#
#   python       any Python application (FastAPI, Flask, Django, ...)
#   express      Node.js application using Express
#   spring_boot  Java application using Spring Boot (Maven or Gradle)
#
# Implemented but disabled by default:
#   static_site  React / Vue / Angular / Vite build served by nginx
#   nextjs       Next.js server
#   node         other Node.js servers (Fastify, Koa, NestJS, plain node)
#   java         Java without Spring Boot
#   go           Go modules

ALL_STACKS = (
    "python", "express", "spring_boot",
    "static_site", "nextjs", "node", "java", "go",
)

DEFAULT_STACKS = ("python", "express", "spring_boot")


def stack_for(
    runtime: str | None,
    framework: str | None,
    application_kind: str | None = None,
) -> str | None:
    """Map a runtime and framework to a stack identifier."""

    if runtime == "python":
        return "python"

    if runtime == "node":
        if application_kind == "static_site":
            return "static_site"
        if framework == "Express":
            return "express"
        if framework == "Next.js":
            return "nextjs"
        return "node"

    if runtime == "java":
        return "spring_boot" if framework == "Spring Boot" else "java"

    if runtime == "go":
        return "go"

    return None
