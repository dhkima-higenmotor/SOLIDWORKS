"""Repository asset path tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from Solidworks.paths import REPO_ASSETS, RepoLayout, find_repo_root, resolve_path


def test_find_repo_root_walks_up_to_pyproject() -> None:
    nested = Path(__file__).resolve().parent / "a" / "b"
    root = find_repo_root(nested)
    assert (root / "pyproject.toml").is_file()


def test_layout_maps_asset_ids_to_folders(tmp_path: Path) -> None:
    layout = RepoLayout(tmp_path)
    assert layout.asset("templates") == tmp_path / "templates"
    assert layout.asset("design_library") == tmp_path / "LIB"
    assert layout.templates == tmp_path / "templates"


def test_unknown_asset_raises_key_error(tmp_path: Path) -> None:
    layout = RepoLayout(tmp_path)
    with pytest.raises(KeyError):
        layout.asset("nope")


def test_missing_assets_lists_absent_folders(tmp_path: Path) -> None:
    (tmp_path / "templates").mkdir()
    layout = RepoLayout(tmp_path)
    missing = layout.missing_assets()
    assert "templates" not in missing
    assert "design_library" in missing
    assert len(missing) == len(REPO_ASSETS) - 1


def test_resolve_path_handles_relative_and_absolute(tmp_path: Path) -> None:
    assert resolve_path("templates", tmp_path) == tmp_path / "templates"
    assert resolve_path("~", tmp_path).is_absolute()
    assert resolve_path(str(tmp_path / "x"), tmp_path) == tmp_path / "x"
