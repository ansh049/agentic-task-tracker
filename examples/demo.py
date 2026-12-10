"""Run the offline demo: generate a project, observe one failing test, fix, and commit."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from agentic_coder.config import Settings
from agentic_coder.gateway import MockGateway
from agentic_coder.harness import CommandRunner
from agentic_coder.orchestrator import AgenticOrchestrator


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path("demo-output") / "expense-total",
        help="Use an empty directory or a clean Git repository.",
    )
    parser.add_argument(
        "--unsafe-local-tests",
        action="store_true",
        help="Run generated checks on the host instead of in Docker (trusted code only).",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    settings = Settings.from_env()
    runner = CommandRunner(
        default_timeout_seconds=settings.command_timeout_seconds,
        test_execution="local" if args.unsafe_local_tests else "docker",
        min_coverage=settings.min_coverage,
    )
    result = AgenticOrchestrator(MockGateway(), settings, runner=runner).run(
        "Create a small Python expense-total utility that sums non-negative amounts "
        "in cents, rejects negative values, and includes pytest tests and a README.",
        args.workspace,
        push=False,
    )
    print(f"Demo completed: {result.status}; iterations={result.iterations}")
    print("No network or GitHub push was used.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
