"""Git deployment agent with explicit push opt-in and safe guided fallback."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse

from agentic_coder.errors import HarnessError, WorkspaceError
from agentic_coder.harness import CommandRunner, Workspace
from agentic_coder.skills import Skill


class DeploymentAgent:
    def __init__(self, skill: Skill, runner: CommandRunner) -> None:
        self.skill = skill
        self.runner = runner

    def prepare(self, workspace: Workspace) -> None:
        """Accept only a new empty directory or a clean Git worktree."""
        git_marker = workspace.root / ".git"
        if git_marker.exists():
            tracked = self.runner.git(workspace, "ls-files")
            if tracked.exit_code:
                raise HarnessError("Could not inspect tracked workspace files.")
            if any(_is_sensitive_path(item) for item in tracked.stdout.splitlines()):
                raise WorkspaceError(
                    "Git tracks a file with a secret/private-key filename. Remove it from the "
                    "index before running this deployment workflow."
                )
            status = self.runner.git(workspace, "status", "--porcelain")
            if status.exit_code:
                raise HarnessError("Could not inspect Git status before modifying the workspace.")
            if status.stdout.strip():
                raise WorkspaceError(
                    "Workspace Git tree is not clean. Commit or stash existing work, "
                    "or choose a fresh output directory."
                )
        elif any(workspace.root.iterdir()):
            raise WorkspaceError(
                "Workspace is not empty and is not a Git repository. Use an empty directory "
                "or a clean Git worktree."
            )
        else:
            initialized = self.runner.git(
                workspace,
                "init",
                "--initial-branch=main",
            )
            if initialized.exit_code:
                raise HarnessError("Git could not initialize the new workspace.")

        workspace.ensure_gitignore()

    def validate_resume(self, workspace: Workspace, file_hashes: dict[str, str]) -> None:
        """Reject resumes after untracked edits or changes to previously generated files."""
        git_marker = workspace.root / ".git"
        if not git_marker.exists():
            raise WorkspaceError("Cannot resume because the workspace is not a Git repository.")
        tracked = self.runner.git(workspace, "ls-files")
        if tracked.exit_code:
            raise HarnessError("Could not inspect tracked workspace files.")
        if any(_is_sensitive_path(item) for item in tracked.stdout.splitlines()):
            raise WorkspaceError(
                "Git tracks a file with a secret/private-key filename. Remove it from the "
                "index before resuming."
            )

        status = self.runner.git(
            workspace,
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
        )
        if status.exit_code:
            raise HarnessError("Could not inspect Git status before resuming.")
        allowed_paths = set(file_hashes)
        for entry in status.stdout.split("\x00"):
            if not entry:
                continue
            if len(entry) < 4:
                raise WorkspaceError("Git returned an invalid status while validating resume.")
            status_code, relative_path = entry[:2], entry[3:]
            if "R" in status_code or "C" in status_code or relative_path not in allowed_paths:
                raise WorkspaceError(
                    f"Workspace changed outside the saved run manifest: {relative_path}."
                )

        for relative_path, expected_hash in file_hashes.items():
            path = workspace.safe_path(relative_path)
            if not path.is_file():
                raise WorkspaceError(
                    f"Cannot resume because a saved workspace file is missing: {relative_path}."
                )
            actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                raise WorkspaceError(
                    f"Cannot resume because a saved workspace file changed: {relative_path}."
                )

    def deploy(
        self,
        workspace: Workspace,
        *,
        push: bool,
        remote_url: str | None,
    ) -> dict[str, object]:
        staged_before = self.runner.git(workspace, "diff", "--cached", "--quiet")
        if staged_before.exit_code not in {0, 1}:
            raise HarnessError("Could not inspect the Git index before staging.")
        if staged_before.exit_code == 1:
            raise WorkspaceError(
                "Git has staged changes that were not created by this run; refusing to commit them."
            )

        if remote_url:
            _validate_github_remote(remote_url)
            current = self.runner.git(workspace, "remote", "get-url", "origin")
            if current.exit_code == 0:
                update = self.runner.git(workspace, "remote", "set-url", "origin", remote_url)
            else:
                update = self.runner.git(workspace, "remote", "add", "origin", remote_url)
            if update.exit_code:
                raise HarnessError("Could not configure the requested GitHub origin.")

        staged = self.runner.git(workspace, "add", "--all")
        if staged.exit_code:
            raise HarnessError("Git could not stage project files.")
        status = self.runner.git(workspace, "status", "--porcelain")
        if status.exit_code:
            raise HarnessError("Could not inspect staged project changes.")
        if not status.stdout.strip():
            return {
                "commit_created": False,
                "push_status": "not_requested" if not push else "pending",
                "message": "No project changes were available to commit.",
            }

        commit = self.runner.git(
            workspace,
            "-c",
            "user.name=Agentic Coder",
            "-c",
            "user.email=agentic-coder@users.noreply.github.com",
            "commit",
            "-m",
            "feat: generate project with agentic coder",
        )
        if commit.exit_code:
            raise HarnessError("Git could not create the local project commit.")

        result: dict[str, object] = {
            "commit_created": True,
            "push_status": "not_requested",
            "message": "Tests passed and the project was committed locally.",
        }
        if not push:
            result["message"] = (
                "Tests passed and the project was committed locally. Use --push with a "
                "GitHub remote to publish it."
            )
            return result

        origin = self.runner.git(workspace, "remote", "get-url", "origin")
        if origin.exit_code:
            result["push_status"] = "pending"
            result["message"] = (
                "Local commit succeeded; no origin is configured. Add a GitHub remote, "
                "then run git push -u origin main."
            )
            return result
        _validate_github_remote(origin.stdout.strip())

        pushed = self.runner.git(
            workspace, "push", "--set-upstream", "origin", "main", timeout_seconds=120
        )
        if pushed.exit_code:
            result["push_status"] = "failed"
            result["message"] = (
                "Local commit succeeded, but GitHub push failed. Verify the origin URL and "
                "GitHub authentication (SSH agent or Git Credential Manager), then run "
                "git push -u origin main."
            )
            return result
        result["push_status"] = "succeeded"
        result["message"] = (
            "Tests passed, the project was committed, and the GitHub push succeeded."
        )
        return result


def _validate_github_remote(remote_url: str) -> None:
    if not remote_url or "\n" in remote_url or "\r" in remote_url:
        raise WorkspaceError("GitHub remote URL is empty or malformed.")
    parsed = urlparse(remote_url)
    is_https_github = (
        parsed.scheme == "https"
        and parsed.hostname == "github.com"
        and parsed.username is None
        and parsed.password is None
        and bool(parsed.path.strip("/"))
    )
    is_ssh_github = (
        parsed.scheme == "ssh"
        and parsed.hostname == "github.com"
        and parsed.username in {None, "git"}
        and bool(parsed.path.strip("/"))
    )
    is_scp_github = bool(
        re.fullmatch(r"git@github\.com:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?", remote_url)
    )
    if not (is_https_github or is_ssh_github or is_scp_github):
        raise WorkspaceError(
            "Only credential-free HTTPS or SSH remotes hosted on github.com are supported."
        )


def _is_sensitive_path(relative_path: str) -> bool:
    filename = relative_path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return (
        filename in {".env", "credentials.json", "id_rsa", "id_ed25519", "known_hosts"}
        or (filename.startswith(".env.") and filename != ".env.example")
        or filename.endswith((".pem", ".key"))
    )
