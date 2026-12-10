from __future__ import annotations

from pathlib import Path

import pytest

from agentic_coder.errors import HarnessError, WorkspaceError
from agentic_coder.harness import _SANDBOX_SCRIPT, CommandRunner, Workspace


def test_workspace_rejects_parent_traversal(tmp_path: Path) -> None:
    workspace = Workspace.prepare(tmp_path / "project")

    with pytest.raises(WorkspaceError):
        workspace.safe_path("../outside.txt")


def test_workspace_rejects_windows_absolute_and_backslash_paths(tmp_path: Path) -> None:
    workspace = Workspace.prepare(tmp_path / "project")

    with pytest.raises(WorkspaceError):
        workspace.safe_path(r"..\outside.txt")
    with pytest.raises(WorkspaceError):
        workspace.safe_path("C:/outside.txt")


def test_workspace_refuses_secret_file_targets(tmp_path: Path) -> None:
    workspace = Workspace.prepare(tmp_path / "project")

    with pytest.raises(WorkspaceError):
        workspace.safe_path(".env")
    with pytest.raises(WorkspaceError):
        workspace.safe_path("config/private.pem")
    assert workspace.safe_path(".env.example").name == ".env.example"


def test_workspace_refuses_run_state_file_targets(tmp_path: Path) -> None:
    workspace = Workspace.prepare(tmp_path / "project")

    with pytest.raises(WorkspaceError):
        workspace.safe_path(".agentic-coder/state.json")

    workspace.write_state({"status": "testing"})
    assert (workspace.root / ".agentic-coder" / "state.json").is_file()


def test_context_does_not_read_environment_secrets(tmp_path: Path) -> None:
    from agentic_coder.context import ContextBuilder

    workspace = Workspace.prepare(tmp_path / "project")
    workspace.write_text("README.md", "public project overview")
    (workspace.root / ".env").write_text("API_TOKEN=should-not-be-sent", encoding="utf-8")

    context = ContextBuilder().build(workspace)

    assert "public project overview" in context
    assert "should-not-be-sent" not in context


def test_generated_checks_require_docker_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = Workspace.prepare(tmp_path / "project")
    monkeypatch.setattr("agentic_coder.harness.shutil.which", lambda _: None)
    runner = CommandRunner(test_execution="docker")

    with pytest.raises(HarnessError, match="Docker is required"):
        runner.run_quality_checks(workspace)


def test_docker_quality_checks_are_read_only_network_isolated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import subprocess

    compile(_SANDBOX_SCRIPT, "<sandbox-runner>", "exec")
    workspace = Workspace.prepare(tmp_path / "project")
    workspace.write_text("app.py", "print('safe')\n")
    workspace.write_text(".env.example", "API_TOKEN=placeholder\n")
    (workspace.root / ".env").write_text("API_TOKEN=host-secret\n", encoding="utf-8")
    runner = CommandRunner(test_execution="docker")
    monkeypatch.setattr(runner, "_ensure_sandbox_image", lambda: None)
    monkeypatch.setattr(
        "agentic_coder.harness.shutil.which",
        lambda executable: "docker.exe" if executable == "docker" else None,
    )
    commands: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        del kwargs
        commands.append(command)
        mount = command[command.index("--mount") + 1]
        source = Path(mount.split(",")[1].split("=", 1)[1])
        assert source != workspace.root
        assert (source / "app.py").is_file()
        assert (source / ".env.example").is_file()
        assert not (source / ".env").exists()
        return subprocess.CompletedProcess(
            command,
            0,
            "=== agentic-gate:ruff:0 ===\n"
            "=== agentic-gate:mypy:0 ===\n"
            "=== agentic-gate:pytest:0 ===\n3 passed\nTOTAL 1 0 100%\n",
            "",
        )

    monkeypatch.setattr("agentic_coder.harness.subprocess.run", fake_run)

    result = runner.run_quality_checks(workspace)

    assert result.success is True
    assert result.coverage == 100
    assert result.gates == {"ruff": True, "mypy": True, "pytest": True}
    command = commands[0]
    assert "--network=none" in command
    assert "--pull=never" in command
    assert "--read-only" in command
    assert "--cap-drop=ALL" in command
    assert "--memory=512m" in command
    assert "target=/workspace,readonly" in command[command.index("--mount") + 1]
