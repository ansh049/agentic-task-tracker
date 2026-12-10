"""Environment-backed settings for the OpenAI-compatible gateway and pipeline."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from urllib.parse import urlparse

from dotenv import load_dotenv

from agentic_coder.errors import ConfigurationError


@dataclass(frozen=True)
class Settings:
    gateway_base_url: str
    gateway_api_key: str | None
    gateway_model: str
    gateway_timeout_seconds: int
    command_timeout_seconds: int
    max_iterations: int
    gateway_max_retries: int = 2
    gateway_input_cost_per_million: float | None = None
    gateway_output_cost_per_million: float | None = None
    min_coverage: int = 70

    @classmethod
    def from_env(cls, *, load_dotenv_file: bool = True) -> Settings:
        if load_dotenv_file:
            load_dotenv(override=False)

        base_url = os.getenv("GATEWAY_BASE_URL", "https://api.omniroute.ai/v1").strip()
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ConfigurationError("GATEWAY_BASE_URL must be an absolute HTTP(S) URL.")
        if parsed.username or parsed.password:
            raise ConfigurationError("Do not put gateway credentials in GATEWAY_BASE_URL.")

        timeout = _read_positive_int("GATEWAY_TIMEOUT_SECONDS", "120")
        if timeout > 900:
            raise ConfigurationError("GATEWAY_TIMEOUT_SECONDS must not exceed 900.")
        command_timeout = _read_positive_int("COMMAND_TIMEOUT_SECONDS", "120")
        if command_timeout > 900:
            raise ConfigurationError("COMMAND_TIMEOUT_SECONDS must not exceed 900.")
        max_iterations = _read_positive_int("AGENTIC_CODER_MAX_ITERATIONS", "3")
        if max_iterations > 5:
            raise ConfigurationError("AGENTIC_CODER_MAX_ITERATIONS must be between 1 and 5.")
        max_retries = _read_non_negative_int("GATEWAY_MAX_RETRIES", "2")
        if max_retries > 5:
            raise ConfigurationError("GATEWAY_MAX_RETRIES must not exceed 5.")
        min_coverage = _read_non_negative_int("AGENTIC_CODER_MIN_COVERAGE", "70")
        if min_coverage > 100:
            raise ConfigurationError("AGENTIC_CODER_MIN_COVERAGE must not exceed 100.")

        api_key = os.getenv("GATEWAY_API_KEY") or os.getenv("OMNIROUTE_API_KEY")
        model = os.getenv("GATEWAY_MODEL", "gpt-4o-mini").strip()
        if not model:
            raise ConfigurationError("GATEWAY_MODEL cannot be empty.")
        input_cost = _read_optional_non_negative_float("GATEWAY_INPUT_COST_PER_MILLION")
        output_cost = _read_optional_non_negative_float("GATEWAY_OUTPUT_COST_PER_MILLION")

        return cls(
            gateway_base_url=base_url.rstrip("/"),
            gateway_api_key=api_key.strip() if api_key else None,
            gateway_model=model,
            gateway_timeout_seconds=timeout,
            command_timeout_seconds=command_timeout,
            max_iterations=max_iterations,
            gateway_max_retries=max_retries,
            gateway_input_cost_per_million=input_cost,
            gateway_output_cost_per_million=output_cost,
            min_coverage=min_coverage,
        )

    def require_gateway_key(self) -> str:
        if not self.gateway_api_key:
            raise ConfigurationError(
                "Set GATEWAY_API_KEY (or OMNIROUTE_API_KEY), or run with --mock."
            )
        return self.gateway_api_key


def _read_positive_int(name: str, default: str) -> int:
    raw_value = os.getenv(name, default)
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a positive integer.") from exc
    if value < 1:
        raise ConfigurationError(f"{name} must be a positive integer.")
    return value


def _read_non_negative_int(name: str, default: str) -> int:
    raw_value = os.getenv(name, default)
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a non-negative integer.") from exc
    if value < 0:
        raise ConfigurationError(f"{name} must be a non-negative integer.")
    return value


def _read_optional_non_negative_float(name: str) -> float | None:
    raw_value = os.getenv(name)
    if raw_value is None or not raw_value.strip():
        return None
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a non-negative number.") from exc
    if not math.isfinite(value) or value < 0:
        raise ConfigurationError(f"{name} must be a finite, non-negative number.")
    return value
