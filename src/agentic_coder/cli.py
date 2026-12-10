"""Command-line entry point."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from agentic_coder.config import Settings
from agentic_coder.errors import AgenticCoderError
from agentic_coder.gateway import GoogleADKGateway, MockGateway
from agentic_coder.harness import CommandRunner
from agentic_coder.orchestrator import AgenticOrchestrator


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentic-coder",
        description="Plan, implement, test, debug, and optionally push a small Python project.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="Run the bounded multi-agent workflow.")
    run_parser.add_argument("--prompt", required=True, help="Natural-language project requirement.")
    run_parser.add_argument(
        "--workspace",
        required=True,
        type=Path,
        help="Target directory; must be empty or a clean Git repository.",
    )
    run_parser.add_argument(
        "--mock",
        action="store_true",
        help="Use the offline demo backend (creates and then fixes a deliberate test bug).",
    )
    run_parser.add_argument(
        "--max-iterations",
        type=int,
        help="Maximum plan/code/test/fix iterations (1-5; default from environment).",
    )
    run_parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume a failed run in this workspace; provide the original prompt again.",
    )
    run_parser.add_argument(
        "--unsafe-local-tests",
        action="store_true",
        help="Run generated checks on the host instead of in Docker (trusted code only).",
    )
    run_parser.add_argument(
        "--min-coverage",
        type=int,
        choices=range(101),
        help="Required generated-project test coverage percentage (default: 70).",
    )
    run_parser.add_argument(
        "--skip-ruff",
        action="store_true",
        help="Skip the Ruff quality gate.",
    )
    run_parser.add_argument(
        "--skip-mypy",
        action="store_true",
        help="Skip the mypy quality gate.",
    )
    run_parser.add_argument(
        "--push",
        action="store_true",
        help="Explicitly allow a GitHub push after tests pass.",
    )
    run_parser.add_argument(
        "--remote-url",
        help="Credential-free GitHub HTTPS or SSH remote. Push still requires --push.",
    )
    run_parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable diagnostic logging (secrets are not logged).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        settings = Settings.from_env()
        backend = MockGateway() if args.mock else GoogleADKGateway(settings)
        runner = CommandRunner(
            default_timeout_seconds=settings.command_timeout_seconds,
            test_execution="local" if args.unsafe_local_tests else "docker",
            min_coverage=(
                settings.min_coverage if args.min_coverage is None else args.min_coverage
            ),
            run_ruff=not args.skip_ruff,
            run_mypy=not args.skip_mypy,
        )
        if args.unsafe_local_tests:
            logging.getLogger(__name__).warning(
                "Generated code will run on the host. Use this only for code you trust."
            )
        orchestrator = AgenticOrchestrator(backend, settings, runner=runner)
        result = orchestrator.run(
            args.prompt,
            args.workspace,
            push=args.push,
            remote_url=args.remote_url,
            max_iterations=args.max_iterations,
            resume=args.resume,
        )
    except (AgenticCoderError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"Pipeline status: {result.status}")
    print(f"Workspace: {result.workspace}")
    print(f"Test/fix iterations: {result.iterations}")
    print(f"Tests passed: {result.tests_passed}")
    print(f"State: {result.state_file}")
    if result.deployment:
        print(f"Deployment: {result.deployment['message']}")
        if result.deployment.get("push_status") == "failed":
            return 3
    return 0
