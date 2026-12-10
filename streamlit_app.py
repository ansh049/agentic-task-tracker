"""Local Streamlit interface for the agentic-coder workflow."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import streamlit as st

from agentic_coder.config import Settings
from agentic_coder.errors import AgenticCoderError
from agentic_coder.gateway import GoogleADKGateway, MockGateway
from agentic_coder.harness import CommandRunner
from agentic_coder.orchestrator import AgenticOrchestrator
from agentic_coder.ui_support import (
    resolve_generated_workspace,
    select_workspace_for_run,
)

PROJECT_ROOT = Path(__file__).resolve().parent
PROMPT_TEMPLATES = {
    "Expense total utility (mock demo)": "Create a small tested expense total utility.",
    "Task tracker": (
        "Create a Python task tracker CLI with add, list, complete, and delete commands, "
        "input validation, and pytest coverage."
    ),
    "Inventory API": (
        "Create a small FastAPI inventory API with create, list, update, and delete "
        "endpoints, validation, and pytest tests."
    ),
}


@st.cache_data(ttl=20)
def _docker_engine_available() -> bool:
    docker = shutil.which("docker")
    if docker is None:
        return False
    try:
        result = subprocess.run(
            [docker, "info"],
            capture_output=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _apply_prompt_template() -> None:
    template = st.session_state.get("prompt_template", "Custom")
    if template in PROMPT_TEMPLATES:
        st.session_state["project_prompt"] = PROMPT_TEMPLATES[template]


def _render_result() -> None:
    error = st.session_state.get("last_error")
    if error:
        with st.container(border=True):
            st.error(error)

    result: dict[str, Any] | None = st.session_state.get("last_result")
    if result is None:
        return

    with st.container(border=True):
        st.markdown("### Latest run")
        status_columns = st.columns(3)
        status_columns[0].metric("Pipeline", result["status"].title())
        status_columns[1].metric("Iterations", result["iterations"])
        status_columns[2].metric(
            "Quality gates",
            "Passed" if result["tests_passed"] else "Failed",
        )

        if result["deployment"]:
            deployment = result["deployment"]
            if deployment.get("push_status") == "failed":
                st.warning(deployment["message"])
            else:
                st.success(deployment["message"])

        with st.expander("Workspace and run state"):
            st.code(result["workspace"], language=None)
            st.caption(f"Run state: {result['state_file']}")


st.set_page_config(page_title="Agentic Coder", page_icon=":material/auto_awesome:", layout="wide")
st.markdown(
    """
    <style>
    .stApp {
        background:
            radial-gradient(ellipse at 82% 0%, rgba(80, 120, 255, 0.10), transparent 34%),
            #f5f7fb;
    }
    [data-testid="stMainBlockContainer"] {
        max-width: 1220px;
        padding-top: 2rem;
        padding-bottom: 3rem;
    }
    [data-testid="stSidebar"] {
        background: #eef2f8;
        border-right: 1px solid #e0e6f0;
    }
    .hero {
        padding: 2rem 2.2rem;
        margin-bottom: 1.4rem;
        border-radius: 22px;
        color: #ffffff;
        background: linear-gradient(118deg, #101a36 0%, #1d3c7c 58%, #315ce0 100%);
        box-shadow: 0 16px 38px rgba(27, 55, 116, 0.18);
    }
    .hero-kicker {
        color: #b8cbff;
        font-size: 0.76rem;
        font-weight: 700;
        letter-spacing: 0.14em;
        text-transform: uppercase;
    }
    .hero-title {
        margin: 0.45rem 0 0.5rem;
        color: #ffffff;
        font-size: clamp(1.8rem, 3vw, 2.6rem);
        font-weight: 750;
        line-height: 1.15;
    }
    .hero-copy {
        max-width: 720px;
        margin: 0;
        color: #e0e9ff;
        font-size: 1.02rem;
    }
    [data-testid="stVerticalBlockBorderWrapper"] {
        border-color: #e1e7f0;
        border-radius: 16px;
        background: rgba(255, 255, 255, 0.88);
        box-shadow: 0 5px 18px rgba(19, 35, 67, 0.045);
    }
    [data-testid="stMetric"] {
        padding: 0.85rem 1rem;
        border: 1px solid #e6ebf3;
        border-radius: 13px;
        background: #ffffff;
    }
    div.stButton > button[kind="primary"] {
        min-height: 3rem;
        border: 0;
        border-radius: 11px;
        background: linear-gradient(100deg, #2457d6, #4078f6);
        font-weight: 700;
        box-shadow: 0 7px 16px rgba(37, 87, 214, 0.2);
    }
    div.stButton > button[kind="primary"]:hover {
        border: 0;
        background: linear-gradient(100deg, #1946bd, #3268e6);
        box-shadow: 0 9px 20px rgba(37, 87, 214, 0.28);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <div class="hero">
        <div class="hero-kicker">Agentic Coder / Local workbench</div>
        <div class="hero-title">From project brief to tested code.</div>
        <p class="hero-copy">
            Shape a request, let the agents build and verify it, then choose whether
            to publish the result.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

st.session_state.setdefault("project_prompt", "")
st.session_state.setdefault("workspace_name", "expense-tracker-demo")

docker_available = _docker_engine_available()
st.session_state.setdefault("local_checks_without_docker", not docker_available)
try:
    current_settings = Settings.from_env()
    gateway_key_configured = bool(current_settings.gateway_api_key)
    configuration_error = None
except AgenticCoderError as exc:
    gateway_key_configured = False
    configuration_error = str(exc)

with st.sidebar:
    st.markdown("## Run controls")
    st.caption("Choose the model and quality bar for this run.")
    mode = st.radio(
        "Model backend",
        ("Offline mock", "Live gateway"),
        help="Mock is free of model API calls. Live mode uses GATEWAY_API_KEY from .env.",
    )
    st.caption(
        "Offline mock skips model API calls only. Quality checks use Docker unless you "
        "select local checks below."
    )
    max_iterations = st.slider("Implementation iterations", 1, 5, 3)
    min_coverage = st.slider("Minimum test coverage", 0, 100, 70, format="%d%%")
    resume = st.checkbox(
        "Resume a failed run",
        help="Requires the original prompt, same workspace, and a higher iteration limit.",
    )

    st.divider()
    st.markdown("### Environment")
    st.markdown(f"**Docker sandbox:** {'Ready' if docker_available else 'Unavailable'}")
    st.markdown(f"**Gateway key:** {'Configured' if gateway_key_configured else 'Not configured'}")
    if configuration_error:
        st.warning(configuration_error)
    if not docker_available:
        st.info(
            "Docker is unavailable, so local quality checks are selected by default. "
            "Generated code will run directly on this computer."
        )

st.markdown("### 1. Describe the project")
template_column, workspace_column = st.columns([1, 1], gap="large")
with template_column:
    st.selectbox(
        "Start from a prompt template",
        ("Custom", *PROMPT_TEMPLATES),
        key="prompt_template",
        on_change=_apply_prompt_template,
    )
with workspace_column:
    st.text_input(
        "Workspace folder",
        key="workspace_name",
        help=(
            "Created beneath generated/. A new run uses a numbered sibling if this folder "
            "already contains files; resume uses the selected folder."
        ),
    )

with st.container(border=True):
    prompt = st.text_area(
        "Project brief",
        key="project_prompt",
        placeholder="Describe the features, expected behavior, and tests you want.",
        height=160,
        help="Be specific about commands, screens, inputs, outputs, and acceptance criteria.",
    )

st.markdown("### 2. Choose deployment")
push = st.toggle(
    "Push the generated project to GitHub after quality gates pass",
    value=False,
    help="The workflow always creates a local commit after successful checks.",
)
remote_url = ""
confirm_push = False
if push:
    with st.container(border=True):
        remote_url = st.text_input(
            "Credential-free GitHub HTTPS or SSH remote",
            placeholder="https://github.com/OWNER/REPOSITORY.git",
            help="Authenticate with Git Credential Manager or an SSH agent. Never enter a token.",
        )
        confirm_push = st.checkbox(
            "I confirm this will publish the generated project to that repository."
        )
        st.warning(
            "Push is attempted only after all enabled quality gates pass. "
            "Use an empty repository or a branch that can accept the new commit."
        )

phase_columns = st.columns(4, gap="medium")
for column, number, title, detail in zip(
    phase_columns,
    ("01", "02", "03", "04"),
    ("Plan", "Build", "Verify", "Publish"),
    (
        "Turn the brief into an implementation plan.",
        "Create files in an isolated workspace.",
        "Run Ruff, mypy, and pytest quality gates.",
        "Commit locally; push only with confirmation.",
    ),
    strict=True,
):
    with column, st.container(border=True):
        st.caption(number)
        st.markdown(f"**{title}**")
        st.caption(detail)

unsafe_local_tests = st.checkbox(
    "Run generated-code checks locally (no Docker; unsafe)",
    key="local_checks_without_docker",
    help="Generated code will run on this computer. Enable only for code you fully trust.",
)
if unsafe_local_tests:
    st.warning(
        "Host execution is enabled. Generated code may affect this computer; use only "
        "for code you fully trust."
    )
elif not docker_available:
    st.info(
        "Docker is unavailable. To run without Docker, enable the local-check option above. "
        "This runs generated code directly on your computer."
    )

if mode == "Live gateway":
    st.warning(
        "Live mode sends the prompt and selected project context to your configured gateway. "
        "The API key is read from `.env` and is never displayed here."
    )

run_clicked = st.button("Start agentic run", type="primary", use_container_width=True)
if run_clicked:
    st.session_state.pop("last_result", None)
    st.session_state.pop("last_error", None)
    run_status: Any | None = None
    try:
        if not prompt.strip():
            raise ValueError("Enter a project brief before starting the workflow.")
        if push and (not remote_url.strip() or not confirm_push):
            raise ValueError("Enter a GitHub remote and confirm the push to continue.")

        requested_workspace = resolve_generated_workspace(
            st.session_state.workspace_name,
            PROJECT_ROOT,
        )
        workspace = select_workspace_for_run(
            st.session_state.workspace_name,
            PROJECT_ROOT,
            resume=resume,
        )
        if workspace != requested_workspace:
            selected_name = workspace.relative_to(PROJECT_ROOT / "generated").as_posix()
            st.info(
                f"The selected folder already contains work, which was left untouched. "
                f"This run will use `generated/{selected_name}`."
            )
        settings = Settings.from_env()
        if mode == "Live gateway":
            settings.require_gateway_key()
            backend = GoogleADKGateway(settings)
        else:
            backend = MockGateway()

        if not unsafe_local_tests and not _docker_engine_available():
            raise AgenticCoderError(
                "Docker is required for isolated quality checks but is not available. "
                "Install and start Docker Desktop, or enable 'Run generated-code checks "
                "locally (no Docker; unsafe)' above. Use local checks only for code you trust."
            )

        runner = CommandRunner(
            default_timeout_seconds=settings.command_timeout_seconds,
            test_execution="local" if unsafe_local_tests else "docker",
            min_coverage=min_coverage,
        )
        orchestrator = AgenticOrchestrator(backend, settings, runner=runner)
        run_status = st.status("Running the agentic workflow...", expanded=True)
        run_status.write("Planning, implementing, testing, and preparing deployment.")
        result = orchestrator.run(
            prompt,
            workspace,
            push=push,
            remote_url=remote_url.strip() if push else None,
            max_iterations=max_iterations,
            resume=resume,
        )
        run_status.update(
            label="Workflow completed",
            state="complete",
            expanded=False,
        )
        st.session_state["last_result"] = {
            "status": result.status,
            "workspace": result.workspace,
            "iterations": result.iterations,
            "tests_passed": result.tests_passed,
            "deployment": result.deployment,
            "state_file": result.state_file,
        }
    except (AgenticCoderError, OSError, ValueError) as exc:
        if run_status is not None:
            run_status.update(label="Workflow stopped", state="error", expanded=True)
        st.session_state["last_error"] = str(exc)

st.markdown("### 3. Run activity")
_render_result()
