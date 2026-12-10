from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentic_coder.agents.coder import CoderAgent
from agentic_coder.errors import AgentOutputError
from agentic_coder.harness import Workspace
from agentic_coder.models import Plan
from agentic_coder.skills import SkillLoader


class OutsidePlanBackend:
    def complete(self, role: str, instruction: str, prompt: str) -> str:
        del role, instruction, prompt
        return json.dumps({"summary": "attempt", "files": {"README.md": "unexpected"}})


class GitIgnoreBackend:
    def complete(self, role: str, instruction: str, prompt: str) -> str:
        del role, instruction, prompt
        return json.dumps({"summary": "attempt", "files": {".gitignore": ""}})


def test_coder_cannot_write_files_outside_approved_plan(tmp_path: Path) -> None:
    workspace = Workspace.prepare(tmp_path / "project")
    coder = CoderAgent(OutsidePlanBackend(), SkillLoader().load("coder"))
    plan = Plan(
        milestones=["Implement utility"],
        file_tree=["src/allowed.py"],
        data_flow=["input -> output"],
        edge_cases=["empty input"],
        acceptance_criteria=["works"],
    )

    with pytest.raises(AgentOutputError, match="outside the approved plan"):
        coder.implement("Create utility", plan, workspace, "(empty)", None)

    assert not (workspace.root / "README.md").exists()


def test_coder_cannot_replace_harness_gitignore(tmp_path: Path) -> None:
    workspace = Workspace.prepare(tmp_path / "project")
    coder = CoderAgent(GitIgnoreBackend(), SkillLoader().load("coder"))
    plan = Plan(
        milestones=["Create project"],
        file_tree=[".gitignore"],
        data_flow=["input -> output"],
        edge_cases=["empty input"],
        acceptance_criteria=["works"],
    )

    with pytest.raises(AgentOutputError, match="harness-managed root .gitignore"):
        coder.implement("Create utility", plan, workspace, "(empty)", None)

    assert not (workspace.root / ".gitignore").exists()
