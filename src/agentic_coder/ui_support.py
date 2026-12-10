"""Path validation shared by the local Streamlit interface."""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath


def resolve_generated_workspace(name: str, project_root: Path) -> Path:
    """Resolve a relative workspace name strictly beneath the project's generated directory."""
    value = name.strip()
    normalized = value.replace("\\", "/")
    relative = PurePosixPath(normalized)
    windows_path = PureWindowsPath(value)
    if (
        not normalized
        or "\x00" in value
        or "\n" in value
        or "\r" in value
        or relative.is_absolute()
        or windows_path.drive
        or windows_path.is_absolute()
        or any(part in {"", ".", ".."} for part in relative.parts)
    ):
        raise ValueError("Enter a relative workspace name beneath the generated directory.")

    generated = project_root / "generated"
    if generated.is_symlink():
        raise ValueError("The generated directory cannot be a symbolic link.")
    generated_root = generated.resolve()
    workspace = (generated_root / Path(*relative.parts)).resolve()
    try:
        workspace.relative_to(generated_root)
    except ValueError as exc:
        raise ValueError("Workspace must remain inside the generated directory.") from exc
    if workspace == generated_root:
        raise ValueError("Enter a workspace name beneath the generated directory.")
    return workspace


def select_workspace_for_run(
    name: str,
    project_root: Path,
    *,
    resume: bool = False,
) -> Path:
    """Keep existing workspace data intact by selecting an unused sibling for new runs."""
    requested = resolve_generated_workspace(name, project_root)
    if resume or not requested.exists():
        return requested
    if requested.is_dir() and not any(requested.iterdir()):
        return requested

    relative = PurePosixPath(name.strip().replace("\\", "/"))
    suffix = 2
    while True:
        candidate_name = relative.with_name(f"{relative.name}-{suffix}").as_posix()
        candidate = resolve_generated_workspace(candidate_name, project_root)
        if not candidate.exists() or (candidate.is_dir() and not any(candidate.iterdir())):
            return candidate
        suffix += 1
