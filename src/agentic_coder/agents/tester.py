"""Testing/debugging agent: runs quality gates and returns a bounded diagnosis."""

from __future__ import annotations

from agentic_coder.gateway import AgentBackend
from agentic_coder.harness import CommandRunner, Workspace
from agentic_coder.models import Plan, TestResult
from agentic_coder.skills import Skill


class TestingDebuggingAgent:
    def __init__(self, backend: AgentBackend, skill: Skill, runner: CommandRunner) -> None:
        self.backend = backend
        self.skill = skill
        self.runner = runner

    def run_tests(self, workspace: Workspace) -> TestResult:
        return self.runner.run_pytest(workspace)

    def diagnose(self, plan: Plan, result: TestResult) -> str:
        if result.success:
            return "All tests passed."
        output = result.output[-8_000:] or "(No stdout or stderr captured.)"
        prompt = (
            "Diagnose these quality-gate results for a targeted coding fix. Do not edit files. "
            "Identify the likely root cause and the smallest actionable change. "
            "Do not propose broad refactors.\n\n"
            "Acceptance criteria:\n- "
            + "\n- ".join(plan.acceptance_criteria)
            + f"\n\nQuality-gate exit code: {result.exit_code}\nCaptured output:\n{output}"
        )
        diagnosis = self.backend.complete(
            "tester",
            self.skill.instruction_text(),
            prompt,
        ).strip()
        if not diagnosis:
            return "Tests failed; inspect the captured pytest output and fix the failing behavior."
        return diagnosis[:4_000]
