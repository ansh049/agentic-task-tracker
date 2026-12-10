"""Small, bounded context selection for each model call."""

from __future__ import annotations

from pathlib import Path

from agentic_coder.errors import WorkspaceError
from agentic_coder.harness import Workspace

_SECRET_NAMES = {".env", "id_rsa", "id_ed25519", "credentials.json"}
_SKIP_PARTS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".agentic-coder",
    "node_modules",
}


class ContextBuilder:
    def __init__(
        self,
        *,
        max_files: int = 20,
        max_file_chars: int = 12_000,
        max_total_chars: int = 80_000,
        max_feedback_chars: int = 8_000,
    ) -> None:
        self.max_files = max_files
        self.max_file_chars = max_file_chars
        self.max_total_chars = max_total_chars
        self.max_feedback_chars = max_feedback_chars

    def build(
        self,
        workspace: Workspace,
        paths: list[str] | None = None,
        *,
        feedback: str | None = None,
    ) -> str:
        candidates: list[Path] = []
        if paths:
            for relative_path in paths:
                candidates.append(workspace.safe_path(relative_path))
        else:
            candidates.extend(self._top_level_candidates(workspace.root))

        sections: list[str] = []
        total_chars = 0
        seen: set[Path] = set()
        for path in candidates:
            if path in seen or not self._eligible(path, workspace.root):
                continue
            seen.add(path)
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            text = text[: self.max_file_chars]
            remaining = self.max_total_chars - total_chars
            if remaining <= 0 or len(sections) >= self.max_files:
                break
            text = text[:remaining]
            relative = path.relative_to(workspace.root).as_posix()
            sections.append(f"### {relative}\n```text\n{text}\n```")
            total_chars += len(text)

        if feedback:
            bounded_feedback = feedback[-self.max_feedback_chars :]
            sections.append(f"### Recent test feedback\n{bounded_feedback}")
        return "\n\n".join(sections) or "(No existing project files selected.)"

    @staticmethod
    def _top_level_candidates(root: Path) -> list[Path]:
        try:
            return sorted(root.iterdir(), key=lambda item: item.name.lower())
        except OSError as exc:
            raise WorkspaceError("Could not enumerate workspace files.") from exc

    @staticmethod
    def _eligible(path: Path, root: Path) -> bool:
        try:
            relative = path.relative_to(root)
        except ValueError:
            return False
        if not path.is_file() or path.is_symlink():
            return False
        if path.name.lower() in _SECRET_NAMES or path.name.lower().startswith(".env."):
            return False
        return not any(part.lower() in _SKIP_PARTS for part in relative.parts)
