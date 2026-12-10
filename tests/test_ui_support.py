from pathlib import Path

import pytest

from agentic_coder.ui_support import (
    resolve_generated_workspace,
    select_workspace_for_run,
)


def test_workspace_is_resolved_under_generated_directory(tmp_path: Path) -> None:
    result = resolve_generated_workspace("demo/nested-app", tmp_path)

    assert result == (tmp_path / "generated" / "demo" / "nested-app").resolve()


@pytest.mark.parametrize(
    "name",
    [
        "",
        ".",
        "..",
        "../outside",
        r"..\outside",
        "/outside",
        r"C:\outside",
        r"\\server\share",
    ],
)
def test_workspace_rejects_absolute_or_traversal_names(name: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        resolve_generated_workspace(name, tmp_path)


def test_workspace_rejects_a_symlinked_generated_root(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    generated = tmp_path / "generated"
    try:
        generated.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks are unavailable on this system.")

    with pytest.raises(ValueError, match="symbolic link"):
        resolve_generated_workspace("project", tmp_path)


def test_new_run_uses_unused_sibling_when_workspace_contains_work(tmp_path: Path) -> None:
    existing = resolve_generated_workspace("demo", tmp_path)
    existing.mkdir(parents=True)
    (existing / "unfinished.py").write_text("keep me", encoding="utf-8")
    second = resolve_generated_workspace("demo-2", tmp_path)
    second.mkdir()
    (second / "existing.py").write_text("also keep me", encoding="utf-8")

    selected = select_workspace_for_run("demo", tmp_path)

    assert selected == resolve_generated_workspace("demo-3", tmp_path)
    assert (existing / "unfinished.py").read_text(encoding="utf-8") == "keep me"


def test_resume_keeps_selected_workspace_even_when_it_contains_work(tmp_path: Path) -> None:
    existing = resolve_generated_workspace("demo", tmp_path)
    existing.mkdir(parents=True)
    (existing / "unfinished.py").write_text("keep me", encoding="utf-8")

    selected = select_workspace_for_run("demo", tmp_path, resume=True)

    assert selected == existing
