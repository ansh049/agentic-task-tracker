"""Filesystem, subprocess, pytest, and Git harnesses with bounded permissions."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath
from uuid import uuid4

from agentic_coder.errors import HarnessError, WorkspaceError
from agentic_coder.models import CommandResult, TestResult

_DEFAULT_GITIGNORE = """\
.env
.env.*
!.env.example
.venv/
venv/
__pycache__/
*.py[cod]
.pytest_cache/
.ruff_cache/
.mypy_cache/
.coverage
htmlcov/
build/
dist/
*.egg-info/
.agentic-coder/
*.pem
*.key
id_rsa
id_ed25519
known_hosts
credentials.json
"""
_IGNORED_STATE_DIR = ".agentic-coder"
_SENSITIVE_PATH_PARTS = {
    ".agentic-coder",
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
}
_SENSITIVE_FILE_NAMES = {
    ".env",
    "credentials.json",
    "id_rsa",
    "id_ed25519",
    "known_hosts",
}
_SANDBOX_IMAGE = "agentic-coder-test-runner:0.1.0"
_SANDBOX_SCRIPT = """\
import os
import shutil
import stat
import subprocess
import sys

project = "/tmp/agentic-coder-project"
shutil.copytree(
    "/workspace",
    project,
    ignore=shutil.ignore_patterns(
        ".git", ".venv", "venv", "__pycache__", ".pytest_cache",
        ".ruff_cache", ".mypy_cache", ".agentic-coder", "build", "dist",
        "*.egg-info",
    ),
    symlinks=True,
)
for root, directories, files in os.walk(project):
    root_path = os.path.abspath(root)
    if not os.path.islink(root_path):
        os.chmod(root_path, os.stat(root_path).st_mode | stat.S_IWUSR | stat.S_IXUSR)
    for name in files:
        path = os.path.join(root, name)
        if not os.path.islink(path):
            os.chmod(path, os.stat(path).st_mode | stat.S_IWUSR)
os.chdir(project)
minimum_coverage = sys.argv[1]
run_ruff = sys.argv[2] == "true"
run_mypy = sys.argv[3] == "true"
checks = []
if run_ruff:
    checks.append(("ruff", ["ruff", "check", "."]))
if run_mypy:
    checks.append(
        (
            "mypy",
            [
                "mypy", "--ignore-missing-imports", "--follow-imports=skip",
                "--no-incremental", ".",
            ],
        )
    )
checks.append(
    (
        "pytest",
        [
            "pytest", "-q", "--cov=.", "--cov-report=term-missing",
            f"--cov-fail-under={minimum_coverage}",
        ],
    )
)
failed = False
for name, command in checks:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    print(f"=== agentic-gate:{name}:{result.returncode} ===")
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    failed = failed or result.returncode != 0
sys.exit(1 if failed else 0)
"""


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        if not self.root.is_dir():
            raise WorkspaceError("Workspace path must be a directory.")

    @classmethod
    def prepare(cls, path: Path) -> Workspace:
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise WorkspaceError(f"Could not create workspace: {path}") from exc
        if path.is_symlink():
            raise WorkspaceError("Workspace root cannot be a symbolic link.")
        return cls(path)

    def safe_path(self, relative_path: str) -> Path:
        if (
            not relative_path
            or "\\" in relative_path
            or "\x00" in relative_path
            or "\n" in relative_path
            or "\r" in relative_path
        ):
            raise WorkspaceError("Agent file paths must be non-empty POSIX relative paths.")
        pure_path = PurePosixPath(relative_path)
        if pure_path.is_absolute() or any(part in {"", ".", ".."} for part in pure_path.parts):
            raise WorkspaceError(f"Unsafe workspace path: {relative_path!r}.")
        if pure_path.parts and ":" in pure_path.parts[0]:
            raise WorkspaceError(f"Unsafe workspace path: {relative_path!r}.")
        if any(part.lower() in _SENSITIVE_PATH_PARTS for part in pure_path.parts):
            raise WorkspaceError(f"Protected workspace path: {relative_path!r}.")
        filename = pure_path.name.lower()
        if (
            filename in _SENSITIVE_FILE_NAMES
            or (filename.startswith(".env.") and filename != ".env.example")
            or filename.endswith((".pem", ".key"))
        ):
            raise WorkspaceError(f"Protected workspace file: {relative_path!r}.")

        candidate = self.root.joinpath(*pure_path.parts)
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise WorkspaceError(f"Workspace path escapes its root: {relative_path!r}.") from exc
        current = self.root
        for part in pure_path.parts:
            current = current / part
            if current.is_symlink():
                raise WorkspaceError(f"Symbolic links are not writable: {relative_path!r}.")
        return resolved

    def write_text(self, relative_path: str, content: str) -> Path:
        path = self.safe_path(relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".agentic-tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(content)
            temporary_path.replace(path)
        except OSError as exc:
            if temporary_path:
                temporary_path.unlink(missing_ok=True)
            raise WorkspaceError(f"Could not write workspace file: {relative_path}.") from exc
        return path

    def write_state(self, state: dict[str, object]) -> Path:
        import json

        state_directory = self.root / _IGNORED_STATE_DIR
        if state_directory.is_symlink():
            raise WorkspaceError("Run-state directory cannot be a symbolic link.")
        state_directory.mkdir(exist_ok=True)
        path = state_directory / "state.json"
        if path.is_symlink():
            raise WorkspaceError("Run-state file cannot be a symbolic link.")
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=state_directory,
                prefix=".state.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
            temporary_path.replace(path)
        except OSError as exc:
            if temporary_path:
                temporary_path.unlink(missing_ok=True)
            raise WorkspaceError("Could not write run state.") from exc
        return path

    def ensure_gitignore(self) -> None:
        path = self.root / ".gitignore"
        if path.exists() and path.is_symlink():
            raise WorkspaceError(".gitignore cannot be a symbolic link.")
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        missing = [
            line
            for line in _DEFAULT_GITIGNORE.splitlines()
            if line not in {entry.strip() for entry in existing.splitlines()}
        ]
        if missing:
            suffix = "" if not existing or existing.endswith("\n") else "\n"
            path.write_text(
                existing + suffix + "\n".join(missing) + "\n",
                encoding="utf-8",
                newline="\n",
            )


class CommandRunner:
    """Run local commands or execute generated quality checks in an isolated container."""

    def __init__(
        self,
        *,
        default_timeout_seconds: int = 120,
        test_execution: str = "docker",
        min_coverage: int = 70,
        run_ruff: bool = True,
        run_mypy: bool = True,
    ) -> None:
        if test_execution not in {"docker", "local"}:
            raise ValueError("test_execution must be 'docker' or 'local'.")
        if not 0 <= min_coverage <= 100:
            raise ValueError("min_coverage must be between 0 and 100.")
        self.default_timeout_seconds = default_timeout_seconds
        self.test_execution = test_execution
        self.min_coverage = min_coverage
        self.run_ruff = run_ruff
        self.run_mypy = run_mypy
        self._sandbox_image_ready = False

    def run(
        self,
        argv: list[str],
        *,
        workspace: Workspace,
        timeout_seconds: int | None = None,
    ) -> CommandResult:
        if not argv or not all(isinstance(item, str) and item for item in argv):
            raise HarnessError("Commands must be provided as a non-empty argument list.")
        executable = argv[0]
        is_python = os.path.normcase(os.path.abspath(executable)) == os.path.normcase(
            os.path.abspath(sys.executable)
        )
        is_git = executable.lower() in {"git", "git.exe"} and bool(shutil.which(executable))
        if not is_python and not is_git:
            raise HarnessError(
                "The command harness only permits the current Python interpreter and Git."
            )

        working_directory = workspace.root
        if not working_directory.is_dir():
            raise HarnessError("Command working directory does not exist.")
        started = time.monotonic()
        try:
            completed = subprocess.run(
                argv,
                cwd=working_directory,
                env=_safe_environment(),
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds or self.default_timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise HarnessError(
                f"Command exceeded its {timeout_seconds or self.default_timeout_seconds}s timeout."
            ) from exc
        except OSError as exc:
            raise HarnessError(f"Could not start command: {Path(executable).name}.") from exc

        return CommandResult(
            argv=tuple(argv),
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            duration_seconds=time.monotonic() - started,
        )

    def run_pytest(self, workspace: Workspace) -> TestResult:
        return self.run_quality_checks(workspace)

    def run_quality_checks(self, workspace: Workspace) -> TestResult:
        if self.test_execution == "docker":
            return self._run_sandboxed_quality_checks(workspace)

        checks: list[tuple[str, CommandResult]] = []
        if self.run_ruff:
            checks.append(
                (
                    "ruff",
                    self.run(
                        [sys.executable, "-m", "ruff", "check", "."],
                        workspace=workspace,
                    ),
                )
            )
        if self.run_mypy:
            checks.append(
                (
                    "mypy",
                    self.run(
                        [
                            sys.executable,
                            "-m",
                            "mypy",
                            "--ignore-missing-imports",
                            "--follow-imports=skip",
                            "--no-incremental",
                            ".",
                        ],
                        workspace=workspace,
                    ),
                )
            )
        checks.append(
            (
                "pytest",
                self.run(
                    [
                        sys.executable,
                        "-m",
                        "pytest",
                        "-q",
                        "--cov=.",
                        "--cov-report=term-missing",
                        f"--cov-fail-under={self.min_coverage}",
                    ],
                    workspace=workspace,
                ),
            )
        )
        return _quality_result(checks)

    def _run_sandboxed_quality_checks(self, workspace: Workspace) -> TestResult:
        self._ensure_sandbox_image()
        docker = shutil.which("docker")
        if not docker:
            raise HarnessError(
                "Docker is required for generated-code checks. Install and start Docker, "
                "or pass --unsafe-local-tests only for code you trust."
            )
        try:
            with tempfile.TemporaryDirectory(prefix="agentic-coder-sandbox-") as directory:
                staged_workspace = Path(directory) / "workspace"
                shutil.copytree(
                    workspace.root,
                    staged_workspace,
                    ignore=_sandbox_ignore,
                    symlinks=True,
                )
                return self._run_sandbox_container(
                    workspace,
                    staged_workspace,
                    docker,
                )
        except OSError as exc:
            raise HarnessError("Could not prepare a sanitized sandbox workspace.") from exc

    def _run_sandbox_container(
        self,
        workspace: Workspace,
        staged_workspace: Path,
        docker: str,
    ) -> TestResult:
        workspace_path = str(staged_workspace)
        if any(character in workspace_path for character in (",", "\n", "\r")):
            raise HarnessError("Docker sandbox paths cannot contain commas or newlines.")
        container_name = f"agentic-coder-{uuid4().hex}"
        command = [
            docker,
            "run",
            "--rm",
            "--pull=never",
            "--name",
            container_name,
            "--network=none",
            "--cpus=1",
            "--memory=512m",
            "--memory-swap=512m",
            "--pids-limit=64",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,noexec,size=256m,mode=1777",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=1000:1000",
            "--mount",
            f"type=bind,source={workspace_path},target=/workspace,readonly",
            "--workdir=/tmp",
            "--entrypoint=python",
            _SANDBOX_IMAGE,
            "-c",
            _SANDBOX_SCRIPT,
            str(self.min_coverage),
            str(self.run_ruff).lower(),
            str(self.run_mypy).lower(),
        ]
        started = time.monotonic()
        timeout = self.default_timeout_seconds
        try:
            completed = subprocess.run(
                command,
                cwd=workspace.root,
                # The Docker CLI uses these variables for the host daemon; none are
                # forwarded into the container because no --env options are supplied.
                env=os.environ.copy(),
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            try:
                cleanup = subprocess.run(
                    [docker, "rm", "--force", container_name],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as cleanup_error:
                raise HarnessError(
                    "Sandboxed quality checks timed out and Docker could not confirm "
                    "container cleanup."
                ) from cleanup_error
            if cleanup.returncode != 0:
                raise HarnessError(
                    "Sandboxed quality checks timed out and Docker could not confirm "
                    "container cleanup."
                ) from exc
            raise HarnessError(
                f"Sandboxed quality checks exceeded their {timeout}s timeout."
            ) from exc
        except OSError as exc:
            raise HarnessError("Could not start Docker for sandboxed quality checks.") from exc

        output = "\n".join(part for part in (completed.stdout, completed.stderr) if part).strip()
        gates = {
            match.group(1): int(match.group(2)) == 0
            for match in re.finditer(r"=== agentic-gate:(\w+):(\d+) ===", output)
        }
        expected_gates = {"pytest"}
        if self.run_ruff:
            expected_gates.add("ruff")
        if self.run_mypy:
            expected_gates.add("mypy")
        if set(gates) != expected_gates:
            raise HarnessError(
                "Docker did not report every required quality gate. "
                f"Output: {output[-1_000:] or '(no output)'}"
            )
        return _test_result(
            success=completed.returncode == 0,
            exit_code=completed.returncode,
            output=output,
            duration_seconds=time.monotonic() - started,
            gates=gates,
        )

    def _ensure_sandbox_image(self) -> None:
        if self._sandbox_image_ready:
            return
        docker = shutil.which("docker")
        if not docker:
            raise HarnessError(
                "Docker is required for generated-code checks. Install and start Docker, "
                "or pass --unsafe-local-tests only for code you trust."
            )
        try:
            daemon = subprocess.run(
                [docker, "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HarnessError("Could not connect to the Docker daemon.") from exc
        if daemon.returncode:
            raise HarnessError("Docker is installed but its daemon is unavailable.")

        image = subprocess.run(
            [docker, "image", "inspect", _SANDBOX_IMAGE],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if image.returncode:
            dockerfile_dir = Path(__file__).parent / "sandbox"
            dockerfile = dockerfile_dir / "Dockerfile"
            if not dockerfile.is_file():
                raise HarnessError("The packaged Docker sandbox definition is missing.")
            try:
                built = subprocess.run(
                    [
                        docker,
                        "build",
                        "--tag",
                        _SANDBOX_IMAGE,
                        "--file",
                        str(dockerfile),
                        str(dockerfile_dir),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise HarnessError("Could not build the Docker quality-check image.") from exc
            if built.returncode:
                details = built.stderr.strip()[-1_000:]
                message = "Could not build the Docker quality-check image."
                if details:
                    message = f"{message} {details}"
                raise HarnessError(message)
        self._sandbox_image_ready = True

    def git(self, workspace: Workspace, *args: str, timeout_seconds: int = 30) -> CommandResult:
        if not shutil.which("git"):
            raise HarnessError("Git is required for local deployment; install Git and retry.")
        return self.run(
            ["git", *args],
            workspace=workspace,
            timeout_seconds=timeout_seconds,
        )


def _safe_environment() -> dict[str, str]:
    allowlist = {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "PYTHONUTF8",
        "PYTHONDONTWRITEBYTECODE",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "SSH_AUTH_SOCK",
        "SSH_AGENT_PID",
    }
    return {key: value for key, value in os.environ.items() if key.upper() in allowlist}


def _sandbox_ignore(directory: str, names: list[str]) -> set[str]:
    del directory
    skipped_parts = {
        ".agentic-coder",
        ".aws",
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".ssh",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "venv",
    }
    skipped_files = _SENSITIVE_FILE_NAMES | {".netrc", ".npmrc", ".pypirc"}
    return {
        name
        for name in names
        if name.lower() in skipped_parts
        or name.lower() in skipped_files
        or (name.lower().startswith(".env.") and name.lower() != ".env.example")
        or name.lower().endswith((".pem", ".key"))
        or name.lower().endswith(".egg-info")
    }


def _quality_result(checks: list[tuple[str, CommandResult]]) -> TestResult:
    output_parts: list[str] = []
    gates: dict[str, bool] = {}
    for name, result in checks:
        gates[name] = result.exit_code == 0
        output_parts.append(
            f"=== agentic-gate:{name}:{result.exit_code} ===\n{result.combined_output}"
        )
    output = "\n".join(output_parts).strip()
    exit_code = 0 if all(gates.values()) else 1
    return _test_result(
        success=exit_code == 0,
        exit_code=exit_code,
        output=output,
        duration_seconds=sum(result.duration_seconds for _, result in checks),
        gates=gates,
    )


def _test_result(
    *,
    success: bool,
    exit_code: int,
    output: str,
    duration_seconds: float,
    gates: dict[str, bool],
) -> TestResult:
    pytest_match = re.search(
        r"=== agentic-gate:pytest:\d+ ===(?P<pytest_output>.*?)(?=\n=== agentic-gate:|\Z)",
        output,
        re.DOTALL,
    )
    pytest_output = pytest_match.group("pytest_output") if pytest_match else output
    coverage_match = re.search(
        r"^TOTAL\s+[\d\s]+\s+([\d.]+)%\s*$",
        pytest_output,
        re.IGNORECASE | re.MULTILINE,
    )
    return TestResult(
        success=success,
        exit_code=exit_code,
        passed=_count_summary(pytest_output, "passed"),
        failed=_count_summary(pytest_output, "failed"),
        errors=_count_summary(pytest_output, "error"),
        output=output,
        duration_seconds=duration_seconds,
        coverage=float(coverage_match.group(1)) if coverage_match else None,
        gates=gates,
    )


def _count_summary(output: str, label: str) -> int:
    match = re.search(rf"\b(\d+)\s+{re.escape(label)}\b", output, re.IGNORECASE)
    return int(match.group(1)) if match else 0
