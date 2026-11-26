"""Machine-local config and base-folder resolution tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from Solidworks import config, standard
from Solidworks.paths import RepoLayout
from Solidworks.settings import Standard


def test_load_missing_file_returns_default(tmp_path: Path) -> None:
    loaded = config.load(tmp_path / "missing.json")
    assert loaded.base_path is None


def test_load_broken_json_returns_default(tmp_path: Path) -> None:
    broken = tmp_path / "config.json"
    broken.write_text("{not json", encoding="utf-8")
    assert config.load(broken).base_path is None


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "config.json"
    config.set_base_path(tmp_path, target)
    assert config.load(target).base_path == tmp_path.resolve()

    config.set_base_path(None, target)
    assert config.load(target).base_path is None


def test_set_base_path_rejects_files(tmp_path: Path) -> None:
    file_path = tmp_path / "file.txt"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(NotADirectoryError):
        config.set_base_path(file_path, tmp_path / "config.json")


def test_resolve_base_uses_configured_folder(tmp_path: Path) -> None:
    assert config.resolve_base(config.UserConfig(base_path=tmp_path)) == tmp_path


def test_resolve_base_falls_back_when_folder_is_gone(tmp_path: Path) -> None:
    fallback = config.resolve_base(config.UserConfig(base_path=tmp_path / "gone"))
    assert fallback == config.default_base()


def test_standard_file_prefers_the_base_folder(tmp_path: Path) -> None:
    assert standard.standard_file_for(tmp_path) == standard.STANDARD_FILE

    target = tmp_path / "Solidworks" / "standard.toml"
    target.parent.mkdir()
    target.write_text("[profile]\nname = 'custom'\n", encoding="utf-8")
    assert standard.standard_file_for(tmp_path) == target


def test_capture_target_uses_a_project_folder(tmp_path: Path) -> None:
    # Not a project folder -> write to the bundled definition
    assert standard.capture_target_for(tmp_path) == standard.STANDARD_FILE

    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    assert standard.capture_target_for(tmp_path) == tmp_path / "Solidworks" / "standard.toml"

    (tmp_path / "Solidworks").mkdir(parents=True, exist_ok=True)
    target = tmp_path / "Solidworks" / "standard.toml"
    target.write_text("[profile]\nname = 'x'\n", encoding="utf-8")
    assert standard.capture_target_for(tmp_path) == target


def test_relative_standard_paths_follow_the_base(tmp_path: Path) -> None:
    layout = RepoLayout(tmp_path)
    loaded = Standard.load(layout=layout)
    paths = [path for location in loaded.file_locations for path in location.paths]
    assert paths and all(str(path).startswith(str(tmp_path)) for path in paths)


def test_custom_base_switches_resolved_paths(tmp_path: Path) -> None:
    other = tmp_path / "other-project"
    other.mkdir()
    default_layout = RepoLayout.discover()
    custom_layout = RepoLayout(other)
    assert default_layout.root != custom_layout.root
    assert Standard.load(layout=custom_layout).file_locations[0].paths[0].parent == other
