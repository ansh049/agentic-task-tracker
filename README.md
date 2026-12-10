# Agentic Coder

A Python 3.11+ multi-agent coding workflow built with **Google Agent Development Kit (ADK)**. It turns a client requirement into a plan, project files and tests, runs isolated quality checks, feeds bounded failures back for a limited number of fixes, and creates a local Git commit. GitHub publishing is optional and requires an explicit `--push`.

The four roles are independently skill-driven: implementation planner, coding agent, testing/debugging agent, and deployment agent. A deterministic offline mock demonstrates the whole loop, including a deliberate first-pass test failure, without an API key. Docker is required for the default sandbox; its first image build downloads the base image and pinned tools.

## Repository layout

```text
src/agentic_coder/       Typed application, agents, gateway, harnesses, sandbox image
streamlit_app.py         Local browser interface for running the workflow
skills/                  Versioned JSON instructions and output contracts
tests/                   Offline unit and integration tests
.github/workflows/       CI and Docker sandbox demo
examples/demo.py         Reproducible mock build/test/fix/commit demo
README.md                Setup, operation, packaging, and recording guide
ARCHITECTURE.md          Architecture and security details
```

## Requirements and setup

- Python 3.11 or newer
- Git 2.28 or newer
- Docker Desktop or Docker Engine (required for default isolated generated-code checks)
- For live mode: an OpenAI-compatible endpoint, a model name accepted by that endpoint, and an API key
- For development checks: install the `dev` extra

PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Set the gateway key in `.env` (never commit this file):

```dotenv
GATEWAY_BASE_URL=https://api.omniroute.ai/v1
GATEWAY_API_KEY=replace-with-your-own-key
GATEWAY_MODEL=gpt-4o-mini
GATEWAY_TIMEOUT_SECONDS=120
GATEWAY_MAX_RETRIES=2
# Optional USD per million tokens for the selected gateway model.
GATEWAY_INPUT_COST_PER_MILLION=
GATEWAY_OUTPUT_COST_PER_MILLION=
COMMAND_TIMEOUT_SECONDS=120
AGENTIC_CODER_MAX_ITERATIONS=3
AGENTIC_CODER_MIN_COVERAGE=70
```

`GATEWAY_API_KEY` takes precedence; `OMNIROUTE_API_KEY` is accepted as a fallback. The SDK model is `openai/<GATEWAY_MODEL>` unless the value already contains a provider prefix. `api_base` and `api_key` are passed explicitly to ADK's `LiteLlm` connector; no key is embedded in source or sent to the test subprocess. The harness does not insert the key into prompts or generated-file context. Do not place secrets in the prompt itself. If your gateway uses different model IDs, set `GATEWAY_MODEL` accordingly. Gateway retries are bounded and apply only to transient errors; token counts, elapsed time, retries, and estimated costs (when both prices are configured) are recorded without logging prompts or keys.

`GATEWAY_BASE_URL` defaults to OmniRoute's OpenAI-compatible `/v1` endpoint. Use any trusted OpenAI-compatible endpoint by overriding it. Keep the key in an environment variable or an ignored `.env` file. Do not put credentials in the endpoint URL or Git remote.

## Streamlit interface

Start the local UI from the project root after installing the dependencies. It includes prompt templates, runtime status, configurable quality gates, resumable runs, and an explicitly confirmed optional GitHub push:

```powershell
streamlit run .\streamlit_app.py --server.address 127.0.0.1
```

Open the localhost URL printed by Streamlit. The UI supports the offline mock or a configured live gateway, writes projects only beneath `generated/`, and requires explicit confirmation before a GitHub push. Offline mock skips model API calls but does not change the test runner. If Docker is unavailable, the UI selects **Run generated-code checks locally (no Docker; unsafe)** by default; generated code will execute directly on your computer. Use local checks only for code you trust, or install and start Docker Desktop for isolated checks. If a selected output folder already contains work, a new run uses the next available numbered sibling and leaves the existing files untouched; resume continues using the selected folder.

## Run the workflow

Live mode:

```powershell
agentic-coder run `
  --prompt "Create a Python CLI expense tracker with add/list/total commands and pytest tests" `
  --workspace .\generated\expense-tracker
```

Offline model mode (no gateway key or model API call; Docker may download its image on first use):

```powershell
agentic-coder run `
  --prompt "Create a Python expense total utility with tests" `
  --workspace .\generated\offline-demo `
  --mock
```

The workspace must be empty or a clean Git worktree. Docker runs Ruff, mypy, and pytest with coverage in a non-root container, with no network, a read-only workspace mount, a writable temporary copy, and CPU, memory, process, and wall-clock limits. The bundled image includes the quality tools but not arbitrary generated-project dependencies; add required packages to the trusted sandbox Dockerfile and rebuild the image rather than installing model-generated requirements on the host.

For trusted code only, an explicit local mode is available:

```powershell
agentic-coder run --prompt "..." --workspace .\generated\trusted-demo --mock --unsafe-local-tests
```

The harness creates `.agentic-coder/state.json` with a versioned plan, bounded iteration summaries, file hashes, gateway usage, and deployment result. It stores a hash of the prompt—not the prompt itself—and never stores the gateway key. If quality gates still fail, the process exits nonzero and keeps the failed worktree for inspection. Resume with the same prompt and workspace, and raise the total iteration limit:

```powershell
agentic-coder run `
  --prompt "the exact original prompt" `
  --workspace .\generated\offline-demo `
  --mock `
  --resume `
  --max-iterations 5
```

Resume refuses a changed prompt, unsupported state, or workspace edits outside the saved file manifest.

The bundled Docker image can be built manually before an offline run:

```powershell
docker build `
  --tag agentic-coder-test-runner:0.1.0 `
  --file .\src\agentic_coder\sandbox\Dockerfile `
  .\src\agentic_coder\sandbox
```

### GitHub deployment

The pipeline initializes or uses the target Git repository and makes a local commit only after tests pass. It never pushes by default. To push, supply a credential-free GitHub remote and the explicit `--push` flag:

```powershell
agentic-coder run `
  --prompt "Create a small tested Python task tracker" `
  --workspace .\generated\task-tracker `
  --min-coverage 80 `
  --skip-mypy `
  --remote-url https://github.com/OWNER/REPOSITORY.git `
  --push
```

Alternatively, create the GitHub repository yourself and use an SSH remote such as `git@github.com:OWNER/REPOSITORY.git`. Authenticate with Git Credential Manager or an SSH agent before running. The deployment agent permits only GitHub HTTPS/SSH remotes, rejects credentials embedded in URLs, excludes secret/config/cache paths through `.gitignore`, and does not print Git push output that could contain credential details. If the remote or authentication is unavailable, the local commit remains and the CLI prints the manual push command. The GitHub repository must already exist; the tool does not create repositories or change GitHub settings.

## Demo and validation

Run the end-to-end mock demo in a fresh output directory (Docker required):

```powershell
python .\examples\demo.py --workspace .\demo-output\expense-total
```

It builds the project, observes and diagnoses one intentional failure, fixes it, runs all quality gates, and commits locally. It does not call a model or push. Use `--unsafe-local-tests` only for this deterministic, trusted mock when Docker is unavailable.

Run this system's tests and quality checks:

```powershell
python -m ruff check src tests examples streamlit_app.py
python -m ruff format --check src tests examples streamlit_app.py
python -m mypy --ignore-missing-imports --follow-imports=skip --no-incremental src\agentic_coder
python -m pytest --cov=agentic_coder --cov-report=term-missing --cov-fail-under=70
```

The GitHub Actions workflow runs these checks across Python 3.11-3.13 and separately runs the containerized demo.

## Skills, context, harness, loops, and FDE

- **Agentic AI skills:** `skills/*.json` defines reusable role names, purposes, instructions, versions, and output contracts. `SkillLoader` validates and loads them; agents receive their role-specific skill.
- **Context engineering:** the context builder selects planned files, excludes secret/cache directories, caps file count and characters, and truncates test diagnostics before each model call.
- **Harness engineering:** workspace writes reject traversal, drive paths, symlinks, and protected paths. The Docker runner is network-isolated and resource-limited; generated workspace files are mounted read-only and copied into a temporary container directory. Host execution requires the explicit `--unsafe-local-tests` flag. Deployment requires every enabled quality gate to pass.
- **Loop engineering:** plan -> code -> Ruff -> mypy -> pytest/coverage -> diagnosis -> fix repeats at most five iterations (default three). Failed runs can resume only with the same prompt, workspace manifest, and an increased iteration limit.
- **Gateway operations:** transient failures receive bounded exponential backoff; successful requests report duration, retries, token usage, and optional cost estimates. Prompt text and credentials are excluded from telemetry.
- **Forward Deployed Engineering (FDE):** start from a client requirement, deliver a tested project and clean local commit, then provide a handoff containing run state, test evidence, deployment outcome, and any manual publish steps.

## Packaging for Google Drive submission

Before packaging or staging, run `git rev-parse --show-toplevel` and verify it points to this project directory. If it points to a parent/home directory, do not run `git add --all`; use a clean clone or a dedicated repository for the assignment.

Create a source ZIP from the project directory in PowerShell. This includes the code, skills, tests, demo, and handoff docs while excluding `.env`, virtual environments, `.git`, caches, and generated outputs:

```powershell
$items = @(
  "src", "skills", "tests", "examples", ".github", "streamlit_app.py",
  "pyproject.toml", "README.md", "ARCHITECTURE.md",
  ".env.example", ".gitignore", ".streamlit\config.toml"
)
Compress-Archive -Path $items -DestinationPath ".\agentic-coder-submission.zip" -Force
```

Before sharing, inspect the archive listing and confirm it contains no `.env`, `.git`, `.venv`, `__pycache__`, run-state file, generated demo output, or credentials. Upload the resulting ZIP to your own Google Drive and set the sharing permissions you intend. This repository does not have Drive credentials or upload automation.

## Demo video checklist

1. Show Python/Git versions and the project tree; keep `.env` and API keys off-screen.
2. Ensure Docker is running before the offline mock, or use `--unsafe-local-tests` only for the trusted demo; configure the gateway key securely before live mode.
3. Use a new target directory; run the task prompt and show the planner's generated milestones/file tree.
4. Show the generated first-pass code and the intentional failing pytest result.
5. Show the testing agent's diagnosis, the bounded second coding iteration, and passing pytest output.
6. Show `.agentic-coder/state.json` summaries and the local Git commit.
7. For GitHub publishing, create/choose a repository, verify authentication, then demonstrate the explicit `--remote-url ... --push` flags and the resulting remote commit.
8. End by showing the final repository tree and the handoff/README. Never reveal `.env`, tokens, credential-manager dialogs, or private repository details.

## SDK verification

The implementation uses the supported `google-adk` Python distribution and Google ADK's `LiteLlm` connector. The installed package release and API shape were checked against the official ADK documentation and source on 2026-12-08:

- [ADK Python quickstart](https://adk.dev/get-started/python/)
- [ADK LiteLLM connector](https://adk.dev/agents/models/litellm/)
- [ADK Runner guide](https://github.com/google/adk-python/tree/main/docs/guides/runners/runner)
- [google-adk on PyPI](https://pypi.org/project/google-adk/)

The connector documentation requires LiteLLM 1.84 or newer. This project sets that lower bound and avoids versions 1.82.7/1.82.8, which the current ADK security notice identifies as compromised releases.
