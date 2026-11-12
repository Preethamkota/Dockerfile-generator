
import re

from app.services.environment_analyzer.resolvers.base import (
    ResolverInput,
    ResolverOutput,
    find_file,
    llm_port,
    valid_port,
)
from app.services.environment_analyzer.schema import (
    ResolvedValue,
    resolved,
    unknown,
)


PROPERTIES_PORT = re.compile(
    r"^\s*server\.port\s*[=:]\s*(?:\$\{\w+:)?(\d{2,5})", re.M
)
YAML_PORT = re.compile(
    r"^server:\s*\n(?:[ \t]+.*\n)*?[ \t]+port:\s*(?:\$\{\w+:)?(\d{2,5})", re.M
)

SPRING_FRAMEWORKS = ("Spring Boot",)


def _detect_port(data: ResolverInput) -> ResolvedValue:

    for path, content in data.files.items():

        if path.endswith("application.properties"):
            match = PROPERTIES_PORT.search(content)
        elif path.endswith(("application.yml", "application.yaml")):
            match = YAML_PORT.search(content)
        else:
            continue

        if match and valid_port(match.group(1)):
            return resolved(int(match.group(1)), "configuration", f"{path}: server.port")

    return llm_port(data) or resolved(8080, "default", "Spring Boot / JVM default port")


def resolve_java(data: ResolverInput) -> ResolverOutput:

    files = data.files
    is_spring = data.component.server_framework in SPRING_FRAMEWORKS
    framework_name = data.component.primary_framework
    notes = []

    if find_file(files, "pom.xml"):
        wrapper = any(
            path.endswith(".mvn/wrapper/maven-wrapper.properties")
            for path in files
        )
        manager = resolved("maven", "configuration", "pom.xml")
        dependency_files = ["pom.xml"]
        install = resolved(
            "mvn -B -q -DskipTests dependency:go-offline",
            "default",
            "Pre-fetch dependencies for layer caching",
        )
        build = resolved("mvn -B -DskipTests package", "configuration", "pom.xml")
        output = resolved("target", "default", "Maven build directory")
        # The maven image is used; the wrapper is not required.
        wrapper = False

    else:
        gradle_file = find_file(files, "build.gradle.kts", "build.gradle")
        wrapper = any(
            path.endswith("gradle/wrapper/gradle-wrapper.properties")
            for path in files
        )
        gradle = "./gradlew" if wrapper else "gradle"
        task = "bootJar" if is_spring else "build"
        manager = resolved("gradle", "configuration", gradle_file)
        dependency_files = []
        install = unknown()
        build = resolved(
            f"{gradle} {task} -x test --no-daemon",
            "configuration",
            gradle_file,
        )
        output = resolved("build/libs", "default", "Gradle build directory")

    if not is_spring:
        notes.append(
            "Non-Spring Java project: the built JAR must declare a "
            "Main-Class to be executable"
        )

    port = _detect_port(data) if is_spring else (llm_port(data) or unknown())
    kind = "server" if is_spring or port.is_known else "cli"

    return ResolverOutput(
        runtime="java",
        framework=(
            resolved(framework_name, "configuration", "build manifest")
            if framework_name else unknown()
        ),
        application_kind=kind,
        package_manager=manager,
        dependency_files=dependency_files,
        install_command=install,
        build_command=build,
        build_output=output,
        entrypoint=resolved("app.jar", "default", "Built application JAR"),
        start_command=resolved("java -jar app.jar", "default", "Executable JAR"),
        port=port,
        install_requires_source=False,
        has_wrapper_script=wrapper,
        notes=notes,
    )
