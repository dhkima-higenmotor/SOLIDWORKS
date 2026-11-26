"""Add Fonts tests (the real user font folder is never touched)."""

from __future__ import annotations

from pathlib import Path

import pytest

from Solidworks import fonts
from Solidworks.paths import RepoLayout


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_source(tmp_path: Path) -> Path:
    source = tmp_path / "src"
    source.mkdir()
    write(source / "alpha.ttf", b"alpha")
    write(source / "beta.otf", b"beta")
    return source


def test_read_font_names_from_repository_font() -> None:
    root = RepoLayout.discover().fonts_truetype
    path = root / "NotoSansKR-Regular.otf"
    if not path.is_file():
        pytest.skip("repository font not available")
    assert fonts.read_font_names(path) == ("Noto Sans KR", "Regular")
    assert fonts.display_name("Noto Sans KR", "Regular") == "Noto Sans KR"
    assert fonts.display_name("Noto Sans KR", "Thin") == "Noto Sans KR Thin"


def test_read_font_names_from_collection() -> None:
    path = RepoLayout.discover().fonts_truetype / "simsun.ttc"
    if not path.is_file():
        pytest.skip("repository font collection not available")
    assert fonts.read_font_names(path) == ("SimSun", "Regular")


def test_registry_value_name_uses_kind() -> None:
    assert (
        fonts.registry_value_name("Noto Sans KR", "Thin", "OpenType")
        == "Noto Sans KR Thin (OpenType)"
    )
    assert fonts.font_kind(Path("x.otf")) == "OpenType"
    assert fonts.font_kind(Path("x.TTC")) == "TrueType"


def test_user_font_dir_is_below_local_appdata() -> None:
    parts = [part.casefold() for part in fonts.user_font_dir().parts]
    assert parts[-3:] == ["microsoft", "windows", "fonts"]


def test_plan_lists_missing_fonts(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    plan = fonts.build_plan(source, tmp_path / "fonts", register=False)

    assert [status.font.name for status in plan.statuses] == ["alpha.ttf", "beta.otf"]
    assert [status.font.name for status in plan.to_copy] == ["alpha.ttf", "beta.otf"]
    assert plan.copy_bytes == len(b"alpha") + len(b"beta")
    assert plan.to_register == []


def test_plan_reuses_identical_file_under_another_name(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    write(destination / "renamed.ttf", b"alpha")

    plan = fonts.build_plan(source, destination, register=False)
    alpha = next(item for item in plan.statuses if item.font.name == "alpha.ttf")
    beta = next(item for item in plan.statuses if item.font.name == "beta.otf")

    assert alpha.copy is False
    assert alpha.target == destination / "renamed.ttf"
    assert beta.copy is True


def test_plan_picks_a_free_name_for_a_different_file(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    write(destination / "beta.otf", b"an older beta")

    plan = fonts.build_plan(source, destination, register=False)
    beta = next(item for item in plan.statuses if item.font.name == "beta.otf")
    assert beta.target == destination / "beta_1.otf"


def test_registry_actions(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    write(destination / "alpha.ttf", b"alpha")
    write(destination / "other.ttf", b"other")

    same = fonts.build_plan(
        source,
        destination,
        user_fonts={"alpha (TrueType)": str(destination / "alpha.ttf")},
        system_font_names=set(),
    )
    alpha = next(item for item in same.statuses if item.font.name == "alpha.ttf")
    assert alpha.registry_action == "registered"

    elsewhere = fonts.build_plan(
        source,
        destination,
        user_fonts={"alpha (TrueType)": str(destination / "other.ttf")},
        system_font_names=set(),
    )
    assert elsewhere.statuses[0].registry_action == "elsewhere"

    broken = fonts.build_plan(
        source,
        destination,
        user_fonts={"alpha (TrueType)": str(destination / "missing.ttf")},
        system_font_names=set(),
    )
    assert broken.statuses[0].registry_action == "register"

    system = fonts.build_plan(
        source,
        destination,
        user_fonts={},
        system_font_names={"Alpha (TrueType)"},
    )
    assert system.statuses[0].registry_action == "elsewhere"

    collection = fonts.build_plan(
        source,
        destination,
        user_fonts={},
        system_font_names={"Alpha & Beta (TrueType)"},
    )
    assert collection.statuses[0].registry_action == "elsewhere"


def test_execute_copies_only_missing_files(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    write(destination / "alpha.ttf", b"alpha")
    plan = fonts.build_plan(source, destination, register=False)

    report = fonts.execute(plan)

    assert report.ok
    assert [item.font.name for item in report.copied] == ["beta.otf"]
    assert [item.font.name for item in report.skipped] == ["alpha.ttf"]
    assert (destination / "beta.otf").read_bytes() == b"beta"
    assert (destination / "alpha.ttf").read_bytes() == b"alpha"


def test_second_run_copies_nothing(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    destination = tmp_path / "fonts"
    fonts.execute(fonts.build_plan(source, destination, register=False))

    plan = fonts.build_plan(source, destination, register=False)
    assert plan.to_copy == []
    assert len(plan.present) == 2
