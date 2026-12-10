# Agentic Coder Architecture

## System context

The system translates a user's requirement into a working, quality-checked project and a local Git commit. Google ADK provides one role-scoped LLM turn at a time through the LiteLLM connector. OmniRoute or another OpenAI-compatible gateway is selected by configuration, not by changing agent logic. Local filesystem, isolated checks, and Git are controlled by deterministic Python harnesses.

```mermaid
flowchart LR
    User[Client requirement] --> CLI[CLI / dotenv settings]
    User --> UI[Local Streamlit UI]
    CLI --> Orchestrator[Bounded orchestrator]
    UI --> Orchestrator
    Orchestrator --> Planner[Implementation Plan Agent]
    Orchestrator --> Coder[Coding Agent]
    Orchestrator --> Tester[Testing & Debugging Agent]
    Orchestrator --> Deployer[Deployment Agent]
    Planner -. role skill + prompt .-> ADK[Google ADK LlmAgent]
    Coder -. role skill + context .-> ADK
    Tester -. bounded failure trace .-> ADK
    ADK --> LiteLLM[LiteLlm OpenAI connector]
    LiteLLM --> Gateway[OmniRoute / configured OpenAI-compatible endpoint]
    Coder --> FS[Workspace file harness]
    Tester --> Runner[Docker quality-check harness]
    Deployer --> Git[Git CLI harness]
    FS --> State[Ignored .agentic-coder/state.json]
    Runner --> State
    Git --> LocalCommit[Local Git commit]
    LocalCommit -->|only with --push| GitHub[Existing GitHub repository]
    Runner -->|failure evidence| Orchestrator
```

## Component responsibilities

| Component | Responsibility |
|---|---|
| `streamlit_app.py` | Provides a local control panel for mock/live runs, quality thresholds, safe workspace selection, and explicitly confirmed GitHub pushes. |
| `ui_support.py` | Restricts UI-selected workspaces to paths beneath the ignored `generated/` directory. |
| `config.py` | Loads `.env` without overwriting process variables; validates URL, model, timeout, and bounded iteration settings. |
| `gateway.py` | Defines the backend abstraction, Google ADK/LiteLLM integration, and deterministic offline mock. |
| `skills.py` and `skills/*.json` | Load validated, versioned role instructions and expected output shapes. |
| `ImplementationPlanAgent` | Produces milestones, safe file tree, data/control flow, edge cases, and acceptance criteria. |
| `CoderAgent` | Receives the approved plan, curated files, and latest test feedback; validates JSON output and writes only workspace-relative text files. |
| `TestingDebuggingAgent` | Runs enabled quality gates, parses test/coverage results, then asks for a concise evidence-based diagnosis when needed. |
| `DeploymentAgent` | Requires an empty directory or clean repository at start, creates a local commit after passing tests, and optionally pushes to a pre-existing GitHub repository. |
| `ContextBuilder` | Selects only planned files and bounded diagnostics; removes secret names, caches, and virtual environments from model context. |
| `Workspace` / `CommandRunner` | Enforce path containment, reject symlinks and protected directories, use shell-free Python/Git commands, apply timeouts, and filter subprocess environment variables. |
| `AgenticOrchestrator` | Owns ordering, max-iteration enforcement, state transitions, and the test-success deployment gate. |

## Data and state flow

1. The CLI or local Streamlit UI loads environment configuration and selects live ADK or offline mock mode.
2. Workspace preflight rejects a dirty Git tree or a non-empty non-Git directory. A new empty directory receives a `main` branch and a secret/cache-aware `.gitignore`.
3. The planner receives the user request and a small set of existing top-level files, then returns a validated plan.
4. The coder receives the plan, only planned/current files, and (after a failure) a clipped traceback plus diagnosis. Generated filenames are checked before any write.
5. The Docker harness runs Ruff, mypy, and pytest with a configurable coverage floor. It disables networking, mounts the workspace read-only, executes a temporary copy as a non-root user, and applies CPU, memory, process, and wall-clock limits. The tester records results and asks for a minimal diagnosis only when a gate fails.
6. The orchestrator records every iteration, state transition, gateway usage, and generated-file hash under the Git-ignored `.agentic-coder/state.json`. It stores only a prompt hash. A failed run can resume when the original prompt matches and the saved workspace manifest is unchanged.
7. Only passing projects reach Git deployment. The Git agent creates one local commit; it contacts GitHub only when the operator explicitly requests `--push`.

State is intentionally local and non-resumable in this first version. It contains the plan, bounded test summaries/diagnoses, and deployment status; it is excluded from Git. The raw prompt, credentials, and model request headers are not written to state.

## Skill format

Each UTF-8 JSON skill specification contains:

```json
{
  "name": "Role name",
  "version": "1.0.0",
  "purpose": "Role objective",
  "instructions": ["Behavioral constraints"],
  "output_contract": "Expected response shape"
}
```

`SkillLoader` validates the fields before constructing the system instruction. Agent output is separately validated against a typed plan or a strict JSON file map; a skill prompt alone is never treated as an execution permission.

## Harness and trust boundaries

- **Filesystem:** model output is data, never a path authority. The coder may write only files enumerated in the approved plan (or below explicitly slash-terminated directory entries), and cannot replace the harness-managed root `.gitignore` or run state. Only POSIX relative paths under the chosen workspace are accepted; drive paths, `..`, symlinks, secret filenames, `.git`, virtual environments, and cache directories are rejected. Text writes are atomic.
- **Commands:** no shell is used for host commands. The container command is assembled from fixed arguments; generated text is never interpolated into a shell command. Host Python/Git commands inherit a small allowlist rather than API keys and arbitrary process environment.
- **Tests:** the default Docker runner disables network access and capabilities, uses a non-root UID, read-only root filesystem and workspace mount, a bounded temporary filesystem, and resource/time limits. It copies source into the temporary filesystem before invoking tools. This reduces host exposure but does not defend against container-runtime or kernel vulnerabilities; do not treat Docker as a perfect security boundary. The bundled image contains pytest, pytest-cov, Ruff, and mypy only. Third-party generated dependencies are deliberately not installed from untrusted manifests.
- **Git:** the deployment agent refuses dirty starting worktrees and staged changes it did not create. It only creates a commit after tests pass. Push is opt-in; credential-bearing remotes are rejected. Repository creation and permissions remain the operator's responsibility.
- **Gateway:** API keys are supplied from environment variables and passed directly to LiteLLM; the harness does not add them to prompts, generated files, or subprocess environments. Do not put secrets in your request text. Gateway calls transmit the request and selected context to the configured provider, so review the endpoint's data-handling policy before sending private code.
- **Model output:** JSON is validated, content/number-of-files limits apply, and generated shell commands are never executed. Generated source and tests remain untrusted. Host execution is available only through the explicit `--unsafe-local-tests` opt-in.

The workspace/path controls reduce accidental exposure but do not replace OS permissions, container isolation, secret scanning, dependency review, CI, or human approval before production deployment.

## Loop and handoff

The default feedback loop is planner -> coder -> Ruff -> mypy -> pytest/coverage -> diagnosis -> coder, with a maximum of three iterations (configurable from one through five). All enabled gates must pass before deployment. Exhaustion exits nonzero, writes a failed state, leaves files for review, and performs no commit/push. Resuming requires the same prompt and unchanged file hashes; user modifications are rejected. Successful gateway telemetry contains elapsed time, retry count, and available token counts. Cost estimates are recorded only when both per-million input/output prices are configured. A successful handoff consists of generated source/tests, quality-gate evidence, an ignored state file, a local commit, and either a successful GitHub push or clear manual push steps.
