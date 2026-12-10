from __future__ import annotations

import pytest

from agentic_coder.config import Settings
from agentic_coder.errors import GatewayError
from agentic_coder.gateway import GoogleADKGateway


def _settings(*, retries: int = 2) -> Settings:
    return Settings(
        gateway_base_url="https://gateway.invalid/v1",
        gateway_api_key="test-key",
        gateway_model="example-model",
        gateway_timeout_seconds=30,
        command_timeout_seconds=30,
        max_iterations=3,
        gateway_max_retries=retries,
        gateway_input_cost_per_million=2.0,
        gateway_output_cost_per_million=4.0,
    )


class TemporaryProviderError(Exception):
    status_code = 503


class UnauthorizedProviderError(Exception):
    status_code = 401


class RetryGateway(GoogleADKGateway):
    def __init__(self, settings: Settings, error: Exception) -> None:
        super().__init__(settings)
        self.error = error
        self.calls = 0

    async def _complete_async(self, role: str, instruction: str, prompt: str) -> str:
        del role, instruction, prompt
        self.calls += 1
        if self.calls == 1:
            raise self.error
        self._last_token_usage = {"input_tokens": 1_000, "output_tokens": 500}
        return "response"


def test_gateway_retries_transient_error_and_records_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("agentic_coder.gateway.time.sleep", lambda _: None)
    backend = RetryGateway(_settings(), TemporaryProviderError("temporary"))

    assert backend.complete("coder", "instruction", "prompt") == "response"
    records = backend.consume_usage()

    assert backend.calls == 2
    assert records[0]["attempts"] == 2
    assert records[0]["input_tokens"] == 1_000
    assert records[0]["output_tokens"] == 500
    assert records[0]["estimated_cost_usd"] == 0.004
    assert backend.consume_usage() == []


def test_gateway_does_not_retry_permanent_provider_error() -> None:
    backend = RetryGateway(_settings(), UnauthorizedProviderError("unauthorized"))

    with pytest.raises(GatewayError):
        backend.complete("planner", "instruction", "prompt")

    assert backend.calls == 1
