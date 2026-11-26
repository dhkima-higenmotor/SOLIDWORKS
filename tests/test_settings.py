"""Standard definition (standard.toml) loading tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from Solidworks.paths import RepoLayout
from Solidworks.settings import SETTING_SEPARATOR, Standard, StandardError


@pytest.fixture()
def layout(tmp_path: Path) -> RepoLayout:
    return RepoLayout(tmp_path)


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "custom.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_bundled_standard_loads_with_expected_entries() -> None:
    standard = Standard.load()
    ids = {location.id for location in standard.file_locations}
    assert {"document_templates", "design_library", "bom_templates"} <= ids
    templates = {template.id for template in standard.default_templates}
    assert templates == {"part", "assembly", "drawing"}
    for location in standard.file_locations:
        assert location.paths and all(path.is_absolute() for path in location.paths)


def test_bundled_standard_paths_exist() -> None:
    standard = Standard.load()
    assert standard.missing_targets() == []


def test_relative_paths_resolve_against_repo_root(layout: RepoLayout, tmp_path: Path) -> None:
    source = _write(
        tmp_path,
        """
[[file_location]]
id = "design_library"
key = "ExtReferences"
value_name = "Content Manager Folders"
paths = ["LIB", "extra"]
""",
    )
    standard = Standard.load(source, layout)
    location = standard.file_locations[0]
    assert location.mode == "merge"
    assert location.paths == (tmp_path / "LIB", tmp_path / "extra")
    assert location.expected() == f"{tmp_path / 'LIB'}{SETTING_SEPARATOR}{tmp_path / 'extra'}"


def test_missing_required_field_reports_location(layout: RepoLayout, tmp_path: Path) -> None:
    source = _write(
        tmp_path,
        """
[[file_location]]
id = "x"
key = "ExtReferences"
paths = ["templates"]
""",
    )
    with pytest.raises(StandardError, match="value_name"):
        Standard.load(source, layout)


def test_invalid_mode_is_rejected(layout: RepoLayout, tmp_path: Path) -> None:
    source = _write(
        tmp_path,
        """
[[file_location]]
id = "x"
key = "ExtReferences"
value_name = "Content Manager Folders"
mode = "append"
paths = ["templates"]
""",
    )
    with pytest.raises(StandardError, match="mode"):
        Standard.load(source, layout)


def test_empty_definition_is_rejected(layout: RepoLayout, tmp_path: Path) -> None:
    source = _write(tmp_path, "[profile]\nname = 'empty'\n")
    with pytest.raises(StandardError, match="no entries defined"):
        Standard.load(source, layout)


def test_invalid_toml_is_wrapped(layout: RepoLayout, tmp_path: Path) -> None:
    source = _write(tmp_path, "[[file_location]\n")
    with pytest.raises(StandardError, match="TOML"):
        Standard.load(source, layout)
