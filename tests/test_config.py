from __future__ import annotations

import pytest

from agentic_coder.config import Settings
from agentic_coder.errors import ConfigurationError


def test_gateway_configuration_reads_base_url_and_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_BASE_URL", "https://gateway.example/v1/")
    monkeypatch.setenv("GATEWAY_API_KEY", "local-test-key")
    monkeypatch.setenv("GATEWAY_MODEL", "test-model")

    settings = Settings.from_env(load_dotenv_file=False)

    assert settings.gateway_base_url == "https://gateway.example/v1"
    assert settings.gateway_api_key == "local-test-key"
    assert settings.gateway_model == "test-model"


def test_gateway_rejects_credentials_embedded_in_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_BASE_URL", "https://user:password@gateway.example/v1")

    with pytest.raises(ConfigurationError):
        Settings.from_env(load_dotenv_file=False)


def test_gateway_reads_retry_cost_and_quality_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GATEWAY_MAX_RETRIES", "4")
    monkeypatch.setenv("GATEWAY_INPUT_COST_PER_MILLION", "1.25")
    monkeypatch.setenv("GATEWAY_OUTPUT_COST_PER_MILLION", "5")
    monkeypatch.setenv("AGENTIC_CODER_MIN_COVERAGE", "82")

    settings = Settings.from_env(load_dotenv_file=False)

    assert settings.gateway_max_retries == 4
    assert settings.gateway_input_cost_per_million == 1.25
    assert settings.gateway_output_cost_per_million == 5
    assert settings.min_coverage == 82


def test_gateway_rejects_non_finite_cost_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GATEWAY_INPUT_COST_PER_MILLION", "nan")

    with pytest.raises(ConfigurationError, match="finite"):
        Settings.from_env(load_dotenv_file=False)
