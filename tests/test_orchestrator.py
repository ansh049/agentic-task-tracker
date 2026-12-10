from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentic_coder.config import Settings
from agentic_coder.errors import LoopLimitError, WorkspaceError
from agentic_coder.gateway import MockGateway
from agentic_coder.harness import CommandRunner
from agentic_coder.orchestrator import AgenticOrchestrator


def test_mock_pipeline_fixes_first_test_failure_and_commits(tmp_path: Path) -> None:
    output = tmp_path / "generated"
    settings = Settings(
        gateway_base_url="https://gateway.invalid/v1",
        gateway_api_key=None,
        gateway_model="example-model",
        gateway_timeout_seconds=30,
        command_timeout_seconds=30,
        max_iterations=3,
    )
    backend = MockGateway()

    result = AgenticOrchestrator(
        backend,
        settings,
        runner=CommandRunner(test_execution="local", min_coverage=70, run_mypy=False),
    ).run(
        "Create a small tested expense total utility.",
        output,
        push=False,
    )

    assert result.status == "success"
    assert result.tests_passed is True
    assert result.iterations == 2
    assert backend.coding_calls == 2
    assert (output / "expense_tracker.py").is_file()
    assert (output / ".agentic-coder" / "state.json").is_file()
    assert result.deployment is not None
    assert result.deployment["commit_created"] is True
    assert result.deployment["push_status"] == "not_requested"


def test_loop_limit_stops_before_deployment(tmp_path: Path) -> None:
    output = tmp_path / "limited"
    settings = Settings(
        gateway_base_url="https://gateway.invalid/v1",
        gateway_api_key=None,
        gateway_model="example-model",
        gateway_timeout_seconds=30,
        command_timeout_seconds=30,
        max_iterations=3,
    )
    orchestrator = AgenticOrchestrator(
        MockGateway(),
        settings,
        runner=CommandRunner(test_execution="local", min_coverage=70, run_mypy=False),
    )

    with pytest.raises(LoopLimitError):
        orchestrator.run(
            "Create a small tested expense total utility.",
            output,
            push=True,
            max_iterations=1,
        )

    state = json.loads((output / ".agentic-coder" / "state.json").read_text(encoding="utf-8"))
    assert state["status"] == "failed"
    assert len(state["iterations"]) == 1
    assert state["deployment"] is None


def test_failed_run_can_resume_with_original_prompt_and_higher_limit(tmp_path: Path) -> None:
    output = tmp_path / "resumable"
    settings = Settings(
        gateway_base_url="https://gateway.invalid/v1",
        gateway_api_key=None,
        gateway_model="example-model",
        gateway_timeout_seconds=30,
        command_timeout_seconds=30,
        max_iterations=3,
    )
    backend = MockGateway()
    orchestrator = AgenticOrchestrator(
        backend,
        settings,
        runner=CommandRunner(test_execution="local", min_coverage=70, run_mypy=False),
    )
    prompt = "Create a small tested expense total utility."

    with pytest.raises(LoopLimitError):
        orchestrator.run(prompt, output, max_iterations=1)

    result = orchestrator.run(prompt, output, max_iterations=3, resume=True)

    assert result.status == "success"
    assert result.iterations == 2
    assert backend.coding_calls == 2
    assert result.deployment is not None
    assert result.deployment["commit_created"] is True


def test_resume_rejects_a_different_prompt_and_workspace_edits(tmp_path: Path) -> None:
    output = tmp_path / "tampered"
    settings = Settings(
        gateway_base_url="https://gateway.invalid/v1",
        gateway_api_key=None,
        gateway_model="example-model",
        gateway_timeout_seconds=30,
        command_timeout_seconds=30,
        max_iterations=3,
    )
    orchestrator = AgenticOrchestrator(
        MockGateway(),
        settings,
        runner=CommandRunner(test_execution="local", min_coverage=70, run_mypy=False),
    )
    prompt = "Create a small tested expense total utility."

    with pytest.raises(LoopLimitError):
        orchestrator.run(prompt, output, max_iterations=1)

    with pytest.raises(WorkspaceError, match="prompt does not match"):
        orchestrator.run("Different request", output, max_iterations=3, resume=True)

    (output / "expense_tracker.py").write_text("# user edit\n", encoding="utf-8")
    with pytest.raises(WorkspaceError, match="changed"):
        orchestrator.run(prompt, output, max_iterations=3, resume=True)
