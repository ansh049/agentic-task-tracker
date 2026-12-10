"""Typed values exchanged between agents and the deterministic harness."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4


@dataclass(frozen=True)
class Plan:
    milestones: list[str]
    file_tree: list[str]
    data_flow: list[str]
    edge_cases: list[str]
    acceptance_criteria: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CommandResult:
    argv: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float

    @property
    def combined_output(self) -> str:
        return "\n".join(part for part in (self.stdout, self.stderr) if part).strip()


@dataclass(frozen=True)
class TestResult:
    success: bool
    exit_code: int
    passed: int
    failed: int
    errors: int
    output: str
    duration_seconds: float
    coverage: float | None = None
    gates: dict[str, bool] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "exit_code": self.exit_code,
            "passed": self.passed,
            "failed": self.failed,
            "errors": self.errors,
            "duration_seconds": round(self.duration_seconds, 3),
            "coverage": self.coverage,
            "gates": dict(self.gates),
        }


@dataclass
class IterationRecord:
    number: int
    test: dict[str, Any]
    diagnosis: str | None = None


@dataclass
class RunState:
    workspace: str
    max_iterations: int
    request_sha256: str | None = None
    run_id: str = field(default_factory=lambda: str(uuid4()))
    schema_version: int = 1
    status: str = "started"
    plan: dict[str, Any] | None = None
    iterations: list[IterationRecord] = field(default_factory=list)
    file_hashes: dict[str, str] = field(default_factory=dict)
    gateway_usage: list[dict[str, Any]] = field(default_factory=list)
    deployment: dict[str, Any] | None = None
    error: str | None = None
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> RunState:
        if value.get("schema_version") != 1:
            raise ValueError("Unsupported run-state schema version.")
        required_text = ("workspace", "run_id", "status", "updated_at")
        if any(not isinstance(value.get(key), str) for key in required_text):
            raise ValueError("Run state is missing required text fields.")
        if not isinstance(value.get("max_iterations"), int):
            raise TypeError("Run state has an invalid iteration limit.")
        request_sha256 = value.get("request_sha256")
        if request_sha256 is not None and not isinstance(request_sha256, str):
            raise ValueError("Run state has an invalid request fingerprint.")
        raw_iterations = value.get("iterations")
        if not isinstance(raw_iterations, list):
            raise TypeError("Run state has an invalid iteration history.")
        iterations: list[IterationRecord] = []
        for item in raw_iterations:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("number"), int)
                or not isinstance(item.get("test"), dict)
                or (item.get("diagnosis") is not None and not isinstance(item["diagnosis"], str))
            ):
                raise ValueError("Run state contains an invalid iteration record.")
            iterations.append(
                IterationRecord(
                    number=item["number"],
                    test=item["test"],
                    diagnosis=item.get("diagnosis"),
                )
            )
        file_hashes = value.get("file_hashes", {})
        gateway_usage = value.get("gateway_usage", [])
        if not isinstance(file_hashes, dict) or not all(
            isinstance(path, str) and isinstance(digest, str)
            for path, digest in file_hashes.items()
        ):
            raise ValueError("Run state contains an invalid file manifest.")
        if not isinstance(gateway_usage, list) or not all(
            isinstance(item, dict) for item in gateway_usage
        ):
            raise ValueError("Run state contains invalid gateway usage records.")
        plan = value.get("plan")
        if plan is not None and not isinstance(plan, dict):
            raise ValueError("Run state contains an invalid plan.")
        deployment = value.get("deployment")
        if deployment is not None and not isinstance(deployment, dict):
            raise ValueError("Run state contains invalid deployment data.")
        error = value.get("error")
        if error is not None and not isinstance(error, str):
            raise ValueError("Run state contains an invalid error.")

        return cls(
            workspace=value["workspace"],
            max_iterations=value["max_iterations"],
            request_sha256=request_sha256,
            run_id=value["run_id"],
            schema_version=1,
            status=value["status"],
            plan=plan,
            iterations=iterations,
            file_hashes=file_hashes,
            gateway_usage=gateway_usage,
            deployment=deployment,
            error=error,
            updated_at=value["updated_at"],
        )

    def touch(self) -> None:
        self.updated_at = datetime.now(UTC).isoformat()


def request_fingerprint(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RunResult:
    status: str
    workspace: str
    iterations: int
    tests_passed: bool
    deployment: dict[str, Any] | None
    state_file: str
    error: str | None = None
