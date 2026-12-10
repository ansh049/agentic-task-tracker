from __future__ import annotations

from pathlib import Path

from agentic_coder.agents.deployer import DeploymentAgent
from agentic_coder.harness import CommandRunner, Workspace
from agentic_coder.skills import SkillLoader


def test_push_without_remote_preserves_commit_and_returns_guidance(tmp_path: Path) -> None:
    workspace = Workspace.prepare(tmp_path / "project")
    runner = CommandRunner()
    deployer = DeploymentAgent(SkillLoader().load("deployer"), runner)
    deployer.prepare(workspace)
    workspace.write_text("README.md", "# Demo\n")

    result = deployer.deploy(workspace, push=True, remote_url=None)

    assert result["commit_created"] is True
    assert result["push_status"] == "pending"
    assert "git push -u origin main" in result["message"]
