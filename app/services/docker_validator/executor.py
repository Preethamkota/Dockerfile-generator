
import json
import logging
import os
import subprocess
import time
import uuid
from dataclasses import dataclass
from typing import Callable

from app.core.config import Settings, get_settings


logger = logging.getLogger(__name__)

# Only these variables reach the Docker CLI. API keys, database URLs and
# other host secrets are never passed to builds or containers.
ALLOWED_ENVIRONMENT = (
    "PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT",
    "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY", "XDG_RUNTIME_DIR",
    "LANG", "LC_ALL",
)


@dataclass
class CommandResult:
    returncode: int
    output: str
    duration_seconds: float
    timed_out: bool = False


CommandRunner = Callable[[list[str], int], CommandResult]


def docker_environment() -> dict[str, str]:

    env = {
        name: os.environ[name]
        for name in ALLOWED_ENVIRONMENT
        if name in os.environ
    }
    env["DOCKER_BUILDKIT"] = "1"
    env["BUILDX_NO_DEFAULT_ATTESTATIONS"] = "1"
    env["DOCKER_CLI_HINTS"] = "false"

    return env


def run_command(arguments: list[str], timeout: int) -> CommandResult:
    """Run a command with a sanitized environment and a timeout."""

    started = time.monotonic()

    try:
        completed = subprocess.run(
            arguments,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=docker_environment(),
            timeout=timeout,
            check=False,
        )

        return CommandResult(
            returncode=completed.returncode,
            output=completed.stdout.decode("utf-8", errors="replace"),
            duration_seconds=time.monotonic() - started,
        )

    except subprocess.TimeoutExpired as error:
        output = error.output or b""
        return CommandResult(
            returncode=-1,
            output=output.decode("utf-8", errors="replace")
            + f"\n[command timed out after {timeout} seconds]",
            duration_seconds=time.monotonic() - started,
            timed_out=True,
        )

    except FileNotFoundError:
        return CommandResult(
            returncode=127,
            output=f"{arguments[0]}: command not found (Docker CLI is not installed)",
            duration_seconds=time.monotonic() - started,
        )


@dataclass
class SmokeTestResult:
    status: str          # running | exited_ok | exited_error | start_failed | skipped
    exit_code: int | None
    logs: str


class DockerExecutor:
    """Docker CLI wrapper used by the build validator."""

    def __init__(
        self,
        settings: Settings | None = None,
        runner: CommandRunner = run_command,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.settings = settings or get_settings()
        self.runner = runner
        self.sleep = sleep

    @property
    def docker(self) -> str:
        return self.settings.DOCKER_BINARY

    def _run(self, *arguments: str, timeout: int | None = None) -> CommandResult:
        return self.runner(
            [self.docker, *arguments],
            timeout or self.settings.DOCKER_COMMAND_TIMEOUT_SECONDS,
        )

    def is_available(self) -> bool:
        return self._run("version", "--format", "{{.Server.Version}}").returncode == 0

    def build(self, context_dir: str, tag: str) -> CommandResult:
        """
        Build an image. No build args, secrets, SSH agents or host
        network are given to the build.
        """

        result = self._run(
            "build",
            "--progress=plain",
            "--label", "dfgen.managed=true",
            "--tag", tag,
            "--file", os.path.join(context_dir, "Dockerfile"),
            context_dir,
            timeout=self.settings.DOCKER_BUILD_TIMEOUT_SECONDS,
        )

        limit = self.settings.DOCKER_MAX_LOG_CHARS

        if len(result.output) > limit:
            result.output = "[log truncated]\n" + result.output[-limit:]

        return result

    def inspect_image(self, tag: str) -> dict | None:

        result = self._run("image", "inspect", "--format", "{{json .}}", tag)

        if result.returncode != 0:
            return None

        try:
            return json.loads(result.output)
        except json.JSONDecodeError:
            return None

    def smoke_test(self, tag: str) -> SmokeTestResult:
        """
        Start the image briefly with no network, limited resources,
        no capabilities and no privilege escalation.
        """

        name = f"dfgen-smoke-{uuid.uuid4().hex[:12]}"
        settings = self.settings

        started = self._run(
            "run", "--detach",
            "--name", name,
            "--network", "none",
            "--memory", settings.DOCKER_SMOKE_MEMORY,
            "--cpus", settings.DOCKER_SMOKE_CPUS,
            "--pids-limit", str(settings.DOCKER_SMOKE_PIDS_LIMIT),
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--label", "dfgen.managed=true",
            tag,
        )

        try:
            if started.returncode != 0:
                return SmokeTestResult("start_failed", started.returncode, started.output)

            self.sleep(settings.DOCKER_SMOKE_TEST_SECONDS)

            state = self._run(
                "inspect", "--format",
                "{{.State.Running}} {{.State.ExitCode}}", name,
            )
            logs = self._run("logs", "--tail", "100", name)

            running, _, exit_code = state.output.strip().partition(" ")

            try:
                code = int(exit_code)
            except ValueError:
                code = None

            if running == "true":
                status = "running"
            elif code == 0:
                status = "exited_ok"
            else:
                status = "exited_error"

            return SmokeTestResult(status, code, logs.output[-4000:])

        finally:
            self._run("rm", "--force", name)

    def remove_image(self, tag: str) -> None:

        result = self._run("image", "rm", "--force", tag)

        if result.returncode != 0:
            logger.warning("Could not remove image %s", tag)
