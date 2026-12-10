"""Code-generation agent with a strict file-write contract."""

from __future__ import annotations

from typing import Any

from agentic_coder.agents.planner import _parse_object
from agentic_coder.errors import AgentOutputError
from agentic_coder.gateway import AgentBackend
from agentic_coder.harness import Workspace
from agentic_coder.models import Plan
from agentic_coder.skills import Skill

_MAX_GENERATED_FILES = 80
_MAX_GENERATED_FILE_CHARS = 200_000
_MAX_GENERATED_TOTAL_CHARS = 1_000_000


class CoderAgent:
    def __init__(self, backend: AgentBackend, skill: Skill) -> None:
        self.backend = backend
        self.skill = skill

    def implement(
        self,
        request: str,
        plan: Plan,
        workspace: Workspace,
        context: str,
        feedback: str | None,
    ) -> str:
        prompt = (
            "Implement the user's project in the target workspace. Return one JSON object "
            'with exactly "summary" (string) and "files" (object mapping safe POSIX '
            "relative paths to complete UTF-8 file contents). Include runnable tests. "
            "Use typed, Ruff-clean code and tests that satisfy the configured coverage gate. "
            "Never include secrets, binaries, absolute paths, or shell commands in output. "
            "Preserve unrelated existing files and use only files needed by the plan.\n\n"
            f"User request:\n{request}\n\nApproved implementation plan:\n"
            f"{_pretty(plan.to_dict())}\n\nCurrent selected files:\n{context}\n\n"
            f"Test failure feedback:\n{feedback or '(No previous test failure.)'}"
        )
        response = self.backend.complete("coder", self.skill.instruction_text(), prompt)
        value: dict[str, Any] = _parse_object(response)
        files = value.get("files")
        summary = value.get("summary")
        if not isinstance(summary, str) or not isinstance(files, dict) or not files:
            raise AgentOutputError(
                "Coder response must contain a summary and a non-empty files object."
            )
        if len(files) > _MAX_GENERATED_FILES:
            raise AgentOutputError("Coder response exceeds the per-iteration file limit.")

        total_chars = 0
        validated: list[tuple[str, str]] = []
        for relative_path, contents in files.items():
            if not isinstance(relative_path, str) or not isinstance(contents, str):
                raise AgentOutputError("Coder file paths and contents must be strings.")
            if relative_path.lower() == ".gitignore":
                raise AgentOutputError("Coder cannot replace the harness-managed root .gitignore.")
            if not _is_authorized_by_plan(relative_path, plan.file_tree):
                raise AgentOutputError(
                    f"Coder attempted to write a file outside the approved plan: {relative_path}."
                )
            if len(contents) > _MAX_GENERATED_FILE_CHARS:
                raise AgentOutputError(f"Generated file is too large: {relative_path}.")
            total_chars += len(contents)
            if total_chars > _MAX_GENERATED_TOTAL_CHARS:
                raise AgentOutputError("Coder response exceeds the total generated-content limit.")
            workspace.safe_path(relative_path)
            validated.append((relative_path, contents))

        for relative_path, contents in validated:
            workspace.write_text(relative_path, contents)
        return summary.strip()


def _pretty(value: dict[str, object]) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, indent=2)


def _is_authorized_by_plan(relative_path: str, planned_paths: list[str]) -> bool:
    from pathlib import PurePosixPath

    candidate = PurePosixPath(relative_path)
    return any(
        candidate == PurePosixPath(raw_path)
        or (raw_path.endswith("/") and PurePosixPath(raw_path.rstrip("/")) in candidate.parents)
        for raw_path in planned_paths
    )
