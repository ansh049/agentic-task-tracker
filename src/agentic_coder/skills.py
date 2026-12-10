"""Load and validate the versioned JSON skill specifications."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentic_coder.errors import AgentOutputError


@dataclass(frozen=True)
class Skill:
    name: str
    version: str
    purpose: str
    instructions: tuple[str, ...]
    output_contract: str

    def instruction_text(self) -> str:
        steps = "\n".join(f"- {item}" for item in self.instructions)
        return (
            f"Role: {self.name}\nPurpose: {self.purpose}\n"
            f"Instructions:\n{steps}\nOutput contract: {self.output_contract}"
        )


class SkillLoader:
    def __init__(self, skills_dir: Path | None = None) -> None:
        source_dir = Path(__file__).resolve().parents[2] / "skills"
        installed_dir = Path(sys.prefix) / "share" / "agentic-coder" / "skills"
        self.skills_dir = skills_dir or (source_dir if source_dir.is_dir() else installed_dir)

    def load(self, name: str) -> Skill:
        if not name.replace("-", "").isalnum():
            raise AgentOutputError(f"Invalid skill name: {name!r}.")
        path = self.skills_dir / f"{name}.json"
        try:
            value: Any = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise AgentOutputError(f"Skill specification is missing: {name}.") from exc
        except json.JSONDecodeError as exc:
            raise AgentOutputError(f"Skill specification is invalid JSON: {name}.") from exc

        if not isinstance(value, dict):
            raise AgentOutputError(f"Skill specification must be a JSON object: {name}.")
        instructions = value.get("instructions")
        if (
            not isinstance(value.get("name"), str)
            or not isinstance(value.get("version"), str)
            or not isinstance(value.get("purpose"), str)
            or not isinstance(instructions, list)
            or not all(isinstance(item, str) for item in instructions)
            or not isinstance(value.get("output_contract"), str)
        ):
            raise AgentOutputError(f"Skill specification has invalid fields: {name}.")

        return Skill(
            name=value["name"],
            version=value["version"],
            purpose=value["purpose"],
            instructions=tuple(instructions),
            output_contract=value["output_contract"],
        )
