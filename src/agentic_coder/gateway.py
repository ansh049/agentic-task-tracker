"""Provider abstraction: Google ADK in production and a deterministic offline mock."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Protocol
from uuid import uuid4

from agentic_coder.config import Settings
from agentic_coder.errors import ConfigurationError, GatewayError

logger = logging.getLogger(__name__)


class AgentBackend(Protocol):
    def complete(self, role: str, instruction: str, prompt: str) -> str:
        """Return one role-scoped response without exposing provider details."""

    def consume_usage(self) -> list[dict[str, int | float | str | None]]:
        """Return and clear usage records for completed requests."""


class GoogleADKGateway:
    """Run one Google ADK LlmAgent turn against the configured LiteLLM gateway."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.api_key = settings.require_gateway_key()
        self._usage_records: list[dict[str, int | float | str | None]] = []

    def complete(self, role: str, instruction: str, prompt: str) -> str:
        started = time.monotonic()
        for attempt in range(self.settings.gateway_max_retries + 1):
            try:
                response = asyncio.run(
                    asyncio.wait_for(
                        self._complete_async(role, instruction, prompt),
                        timeout=self.settings.gateway_timeout_seconds,
                    )
                )
            except ConfigurationError:
                raise
            except Exception as exc:
                if attempt < self.settings.gateway_max_retries and _is_retryable(exc):
                    delay = min(0.25 * (2**attempt), 2.0)
                    logger.warning(
                        "Retrying gateway request for role %s after transient failure "
                        "(attempt %d of %d).",
                        role,
                        attempt + 1,
                        self.settings.gateway_max_retries + 1,
                    )
                    time.sleep(delay)
                    continue
                elapsed = time.monotonic() - started
                logger.error(
                    "Gateway request failed for role %s after %d attempt(s) in %.3fs.",
                    role,
                    attempt + 1,
                    elapsed,
                )
                if isinstance(exc, TimeoutError):
                    raise GatewayError(
                        f"Gateway request for role '{role}' timed out after "
                        f"{self.settings.gateway_timeout_seconds} seconds."
                    ) from exc
                raise GatewayError(
                    f"Gateway request failed for role '{role}'. Check the gateway endpoint, "
                    "model, key, and network connectivity."
                ) from exc

            elapsed = time.monotonic() - started
            record = self._usage_record(role, elapsed, attempt + 1)
            self._usage_records.append(record)
            logger.info(
                "Gateway request completed role=%s attempts=%d duration_seconds=%.3f "
                "input_tokens=%s output_tokens=%s estimated_cost_usd=%s",
                role,
                attempt + 1,
                elapsed,
                record["input_tokens"],
                record["output_tokens"],
                record["estimated_cost_usd"],
            )
            return response
        raise GatewayError(f"Gateway request for role '{role}' exhausted retries.")

    def consume_usage(self) -> list[dict[str, int | float | str | None]]:
        records, self._usage_records = self._usage_records, []
        return records

    async def _complete_async(self, role: str, instruction: str, prompt: str) -> str:
        try:
            from google.adk.agents import LlmAgent
            from google.adk.models.lite_llm import LiteLlm
            from google.adk.runners import Runner
            from google.adk.sessions import InMemorySessionService
            from google.genai import types
        except ImportError as exc:
            raise GatewayError(
                "Google ADK and LiteLLM are required for live mode; install the project "
                "dependencies or run with --mock."
            ) from exc

        model_name = self.settings.gateway_model
        if "/" not in model_name:
            model_name = f"openai/{model_name}"

        model = LiteLlm(
            model=model_name,
            api_base=self.settings.gateway_base_url,
            api_key=self.api_key,
        )
        agent = LlmAgent(
            name=_agent_name(role),
            model=model,
            description=f"Specialized {role} agent.",
            instruction=instruction,
        )
        app_name = "agentic_coder"
        user_id = "local_operator"
        session_id = str(uuid4())
        session_service = InMemorySessionService()
        await session_service.create_session(
            app_name=app_name,
            user_id=user_id,
            session_id=session_id,
        )
        runner = Runner(
            agent=agent,
            app_name=app_name,
            session_service=session_service,
        )
        message = types.Content(
            role="user",
            parts=[types.Part(text=prompt)],
        )
        responses: list[str] = []
        input_tokens = 0
        output_tokens = 0
        has_input_tokens = False
        has_output_tokens = False
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=message,
        ):
            usage = event.usage_metadata
            if usage is not None:
                if usage.prompt_token_count is not None:
                    input_tokens += usage.prompt_token_count
                    has_input_tokens = True
                if usage.candidates_token_count is not None:
                    output_tokens += usage.candidates_token_count
                    has_output_tokens = True
            if not event.is_final_response() or not event.content:
                continue
            for part in event.content.parts or []:
                if part.text:
                    responses.append(part.text)

        response = "\n".join(responses).strip()
        if not response:
            raise GatewayError(f"Gateway returned an empty response for role '{role}'.")
        self._last_token_usage = {
            "input_tokens": input_tokens if has_input_tokens else None,
            "output_tokens": output_tokens if has_output_tokens else None,
        }
        return response

    def _usage_record(
        self,
        role: str,
        duration_seconds: float,
        attempts: int,
    ) -> dict[str, int | float | str | None]:
        token_usage = getattr(self, "_last_token_usage", {})
        input_tokens = token_usage.get("input_tokens")
        output_tokens = token_usage.get("output_tokens")
        estimated_cost: float | None = None
        input_cost = self.settings.gateway_input_cost_per_million
        output_cost = self.settings.gateway_output_cost_per_million
        if (
            isinstance(input_tokens, int)
            and isinstance(output_tokens, int)
            and input_cost is not None
            and output_cost is not None
        ):
            estimated_cost = round(
                (input_tokens * input_cost + output_tokens * output_cost) / 1_000_000,
                8,
            )
        return {
            "role": role,
            "duration_seconds": round(duration_seconds, 3),
            "attempts": attempts,
            "input_tokens": input_tokens if isinstance(input_tokens, int) else None,
            "output_tokens": output_tokens if isinstance(output_tokens, int) else None,
            "estimated_cost_usd": estimated_cost,
        }


def _agent_name(role: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9_]", "_", role)
    if not name or not name[0].isalpha():
        name = f"agent_{name}"
    return name[:60]


def _is_retryable(error: Exception) -> bool:
    if isinstance(error, (TimeoutError, ConnectionError)):
        return True
    status_code = getattr(error, "status_code", None)
    if not isinstance(status_code, int):
        response = getattr(error, "response", None)
        status_code = getattr(response, "status_code", None)
    if isinstance(status_code, int):
        return status_code in {408, 409, 425, 429} or 500 <= status_code <= 599
    error_name = type(error).__name__.lower()
    return any(
        fragment in error_name
        for fragment in ("timeout", "connection", "ratelimit", "serviceunavailable")
    )


class MockGateway:
    """Predictable demo backend that injects one test failure before fixing it."""

    def __init__(self) -> None:
        self.coding_calls = 0

    def consume_usage(self) -> list[dict[str, int | float | str | None]]:
        return []

    def complete(self, role: str, instruction: str, prompt: str) -> str:
        del instruction
        if role == "planner":
            return (
                '{"milestones":["Implement expense total utility",'
                '"Add edge-case tests","Run tests and commit"],'
                '"file_tree":["expense_tracker.py","tests/test_expense_tracker.py",'
                '"README.md"],'
                '"data_flow":["Prompt -> plan -> source and tests -> pytest -> Git"],'
                '"edge_cases":["Empty list","Negative amount"],'
                '"acceptance_criteria":["Totals are accurate","Negative inputs are rejected",'
                '"All pytest tests pass"]}'
            )
        if role == "coder":
            self.coding_calls += 1
            bug = " + 1" if self.coding_calls == 1 else ""
            return _json_payload(
                {
                    "summary": (
                        "Created the expense-total utility with an intentional first-pass "
                        "off-by-one defect."
                        if self.coding_calls == 1
                        else "Fixed the total calculation based on the failing test."
                    ),
                    "files": {
                        "expense_tracker.py": (
                            "def total_expenses(amounts: list[int]) -> int:\n"
                            '    """Return the sum of non-negative expense amounts in cents."""\n'
                            "    if any(amount < 0 for amount in amounts):\n"
                            '        raise ValueError("amounts must be non-negative")\n'
                            f"    return sum(amounts){bug}\n"
                        ),
                        "tests/test_expense_tracker.py": (
                            "import pytest\n"
                            "\n"
                            "from expense_tracker import total_expenses\n\n\n"
                            "def test_sums_expenses_in_cents():\n"
                            "    assert total_expenses([125, 325]) == 450\n\n"
                            "def test_empty_list_totals_zero():\n"
                            "    assert total_expenses([]) == 0\n\n"
                            "def test_rejects_negative_amounts():\n"
                            "    with pytest.raises(ValueError):\n"
                            "        total_expenses([10, -1])\n"
                        ),
                        "README.md": (
                            "# Expense total utility\n\n"
                            "A small Python utility that sums expense amounts in cents and "
                            "rejects negative values.\n\n"
                            "Run tests with `python -m pytest -q`.\n"
                        ),
                    },
                }
            )
        if role == "tester":
            if "failed" not in prompt.lower() and "assert" not in prompt.lower():
                return "No diagnosis needed."
            return (
                "The total is one cent too high for non-empty inputs. Remove the "
                "off-by-one adjustment; preserve negative-value validation."
            )
        raise GatewayError(f"Mock backend has no response configured for role '{role}'.")


def _json_payload(value: dict[str, object]) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)
