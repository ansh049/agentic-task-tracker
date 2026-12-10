"""Implementation-plan agent."""

from __future__ import annotations

import json
import re
from typing import Any

from agentic_coder.errors import AgentOutputError
from agentic_coder.gateway import AgentBackend
from agentic_coder.models import Plan
from agentic_coder.skills import Skill


class ImplementationPlanAgent:
    def __init__(self, backend: AgentBackend, skill: Skill) -> None:
        self.backend = backend
        self.skill = skill

    def plan(self, request: str, context: str) -> Plan:
        prompt = (
            "Create a concise, implementable plan for this user's project. "
            "Do not modify files. Return one JSON object with exactly these fields: "
            "milestones (string array), file_tree (array of safe POSIX relative file paths; "
            "directory entries must end with /), "
            "data_flow (string array), edge_cases (string array), "
            "acceptance_criteria (string array). Do not include the harness-managed root "
            ".gitignore in the file tree.\n\n"
            f"User request:\n{request}\n\nRelevant workspace context:\n{context}"
        )
        response = self.backend.complete("planner", self.skill.instruction_text(), prompt)
        value = _parse_object(response)
        arrays = (
            "milestones",
            "file_tree",
            "data_flow",
            "edge_cases",
            "acceptance_criteria",
        )
        for field in arrays:
            if not isinstance(value.get(field), list) or not all(
                isinstance(item, str) and item.strip() for item in value[field]
            ):
                raise AgentOutputError(
                    f"Planner response field '{field}' must be an array of non-empty strings."
                )
            if len(value[field]) > (80 if field == "file_tree" else 30) or any(
                len(item) > 2_000 for item in value[field]
            ):
                raise AgentOutputError(f"Planner response field '{field}' exceeds its size limit.")
        if not value["milestones"] or not value["file_tree"] or not value["acceptance_criteria"]:
            raise AgentOutputError(
                "Planner must include milestones, at least one file, and acceptance criteria."
            )
        return Plan(**{field: value[field] for field in arrays})


def _parse_object(response: str) -> dict[str, Any]:
    text = response.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise AgentOutputError("Agent response must contain a JSON object.") from None
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AgentOutputError("Agent response contains invalid JSON.") from exc
    if not isinstance(value, dict):
        raise AgentOutputError("Agent response must be a JSON object.")
    return value
