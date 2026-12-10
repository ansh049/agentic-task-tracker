"""Bounded plan -> code -> test/debug -> deploy orchestration."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

from agentic_coder.agents import (
    CoderAgent,
    DeploymentAgent,
    ImplementationPlanAgent,
    TestingDebuggingAgent,
)
from agentic_coder.config import Settings
from agentic_coder.context import ContextBuilder
from agentic_coder.errors import AgenticCoderError, LoopLimitError, WorkspaceError
from agentic_coder.gateway import AgentBackend
from agentic_coder.harness import CommandRunner, Workspace
from agentic_coder.models import (
    IterationRecord,
    Plan,
    RunResult,
    RunState,
    request_fingerprint,
)
from agentic_coder.skills import SkillLoader

logger = logging.getLogger(__name__)


class AgenticOrchestrator:
    def __init__(
        self,
        backend: AgentBackend,
        settings: Settings,
        *,
        skills: SkillLoader | None = None,
        runner: CommandRunner | None = None,
        context_builder: ContextBuilder | None = None,
    ) -> None:
        self.backend = backend
        self.settings = settings
        self.skills = skills or SkillLoader()
        self.runner = runner or CommandRunner(
            default_timeout_seconds=settings.command_timeout_seconds,
            min_coverage=settings.min_coverage,
        )
        self.context_builder = context_builder or ContextBuilder()
        self.planner = ImplementationPlanAgent(backend, self.skills.load("planner"))
        self.coder = CoderAgent(backend, self.skills.load("coder"))
        self.tester = TestingDebuggingAgent(
            backend,
            self.skills.load("tester"),
            self.runner,
        )
        self.deployer = DeploymentAgent(self.skills.load("deployer"), self.runner)

    def run(
        self,
        prompt: str,
        workspace_path: Path,
        *,
        push: bool = False,
        remote_url: str | None = None,
        max_iterations: int | None = None,
        resume: bool = False,
    ) -> RunResult:
        request = prompt.strip()
        if not request:
            raise AgenticCoderError("Project prompt cannot be empty.")
        iteration_limit = self.settings.max_iterations if max_iterations is None else max_iterations
        if iteration_limit < 1 or iteration_limit > 5:
            raise AgenticCoderError("max_iterations must be between 1 and 5.")

        workspace = Workspace.prepare(workspace_path)
        if resume:
            state = self._load_resumable_state(workspace, request, iteration_limit)
            plan = _plan_from_dict(state.plan)
            self.deployer.validate_resume(workspace, state.file_hashes)
            state.max_iterations = iteration_limit
            state.error = None
            state.status = "resuming"
        else:
            self.deployer.prepare(workspace)
            state = RunState(
                workspace=str(workspace.root),
                max_iterations=iteration_limit,
                request_sha256=request_fingerprint(request),
            )
            state.file_hashes = self._snapshot_files(workspace, None)
            plan = None

        self._save_state(workspace, state)
        tests_passed = False

        try:
            if plan is None:
                planning_context = self.context_builder.build(workspace)
                plan = self.planner.plan(request, planning_context)
                self._collect_gateway_usage(state)
                state.plan = plan.to_dict()
                state.status = "planned"
                self._save_state(workspace, state)

            feedback: str | None = None
            next_iteration = len(state.iterations) + 1
            if resume:
                baseline = self.tester.run_tests(workspace)
                if baseline.success:
                    tests_passed = True
                    state.status = "tested"
                    self._save_state(workspace, state)
                else:
                    diagnosis = self.tester.diagnose(plan, baseline)
                    self._collect_gateway_usage(state)
                    feedback = _format_feedback(diagnosis, baseline.output)

            if not tests_passed:
                for number in range(next_iteration, iteration_limit + 1):
                    logger.info(
                        "Starting implementation/test iteration %d of %d.",
                        number,
                        iteration_limit,
                    )
                    context = self.context_builder.build(
                        workspace,
                        plan.file_tree,
                        feedback=feedback,
                    )
                    self.coder.implement(request, plan, workspace, context, feedback)
                    self._collect_gateway_usage(state)
                    state.file_hashes = self._snapshot_files(workspace, plan)
                    state.status = "testing"
                    self._save_state(workspace, state)

                    result = self.tester.run_tests(workspace)
                    result_diagnosis = (
                        None if result.success else self.tester.diagnose(plan, result)
                    )
                    self._collect_gateway_usage(state)
                    state.iterations.append(
                        IterationRecord(
                            number=number,
                            test=result.summary(),
                            diagnosis=result_diagnosis,
                        )
                    )
                    state.status = "tested" if result.success else "testing"
                    self._save_state(workspace, state)
                    if result.success:
                        tests_passed = True
                        break
                    feedback = _format_feedback(result_diagnosis, result.output)

            if not tests_passed:
                state.status = "failed"
                state.error = (
                    f"Quality gates did not pass within {iteration_limit} implementation "
                    "iterations."
                )
                self._save_state(workspace, state)
                raise LoopLimitError(state.error)

            self.deployer.validate_resume(workspace, state.file_hashes)
            state.status = "deploying"
            self._save_state(workspace, state)
            deployment = self.deployer.deploy(
                workspace,
                push=push,
                remote_url=remote_url,
            )
            state.deployment = deployment
            state.status = "completed"
            self._save_state(workspace, state)
            return RunResult(
                status="success",
                workspace=str(workspace.root),
                iterations=len(state.iterations),
                tests_passed=True,
                deployment=deployment,
                state_file=str(workspace.root / ".agentic-coder" / "state.json"),
            )
        except Exception as exc:
            state.status = "failed"
            state.error = str(exc)
            self._save_state(workspace, state)
            raise

    def _load_resumable_state(
        self,
        workspace: Workspace,
        request: str,
        iteration_limit: int,
    ) -> RunState:
        state_directory = workspace.root / ".agentic-coder"
        state_path = state_directory / "state.json"
        if state_directory.is_symlink() or state_path.is_symlink() or not state_path.is_file():
            raise WorkspaceError("No safe saved run state was found in the workspace.")
        try:
            raw_state = json.loads(state_path.read_text(encoding="utf-8"))
            if not isinstance(raw_state, dict):
                raise TypeError("Run state must be a JSON object.")
            state = RunState.from_dict(raw_state)
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise WorkspaceError(f"Saved run state is invalid: {exc}") from exc

        if os.path.normcase(state.workspace) != os.path.normcase(str(workspace.root)):
            raise WorkspaceError("Saved run state belongs to a different workspace.")
        if state.status != "failed" or state.plan is None or state.deployment is not None:
            raise WorkspaceError("Only failed runs with a saved plan and no deployment can resume.")
        if state.request_sha256 != request_fingerprint(request):
            raise WorkspaceError("The supplied prompt does not match the saved run.")
        if state.iterations and state.iterations[-1].test.get("success") is True:
            raise WorkspaceError("A run with passing quality gates cannot be resumed.")
        if iteration_limit <= len(state.iterations):
            raise WorkspaceError(
                "Increase --max-iterations above the number of completed iterations to resume."
            )
        return state

    @staticmethod
    def _snapshot_files(workspace: Workspace, plan: Plan | None) -> dict[str, str]:
        paths = {".gitignore"}
        if plan is not None:
            for planned_path in plan.file_tree:
                path = workspace.safe_path(planned_path.rstrip("/"))
                if planned_path.endswith("/") and path.is_dir():
                    for child in path.rglob("*"):
                        if child.is_symlink():
                            raise WorkspaceError(
                                f"Symbolic links are not allowed in generated files: {child}."
                            )
                        if child.is_file():
                            paths.add(child.relative_to(workspace.root).as_posix())
                elif path.is_file():
                    paths.add(path.relative_to(workspace.root).as_posix())

        hashes: dict[str, str] = {}
        for relative_path in paths:
            path = workspace.safe_path(relative_path)
            if path.is_file():
                hashes[relative_path] = hashlib.sha256(path.read_bytes()).hexdigest()
        return hashes

    def _collect_gateway_usage(self, state: RunState) -> None:
        state.gateway_usage.extend(self.backend.consume_usage())

    @staticmethod
    def _save_state(workspace: Workspace, state: RunState) -> None:
        state.touch()
        workspace.write_state(state.to_dict())


def _plan_from_dict(value: dict[str, Any] | None) -> Plan:
    required = (
        "milestones",
        "file_tree",
        "data_flow",
        "edge_cases",
        "acceptance_criteria",
    )
    if value is None or any(
        not isinstance(value.get(field), list)
        or not all(isinstance(item, str) for item in value[field])
        for field in required
    ):
        raise WorkspaceError("Saved run state contains an invalid implementation plan.")
    return Plan(**{field: value[field] for field in required})


def _format_feedback(diagnosis: str | None, output: str) -> str:
    return (
        f"Root-cause diagnosis:\n{diagnosis or 'Review the failed quality gates.'}\n\n"
        f"Latest bounded quality-gate output:\n{output[-8_000:]}"
    )
