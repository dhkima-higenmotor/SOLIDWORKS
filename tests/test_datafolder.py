"""Tests for :mod:`Solidworks.datafolder` (planning only; nothing is moved)."""

from __future__ import annotations

from pathlib import Path

import pytest

from Solidworks import datafolder


def make_data_dir(root: Path, name: str) -> Path:
    path = root / name
    (path / "lang").mkdir(parents=True)
    return path


@pytest.fixture(autouse=True)
def no_registry_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the tests off the real registry (they only plan)."""
    monkeypatch.setattr(datafolder, "references", lambda path: [])


def test_rewritten_keeps_trailing_separator() -> None:
    old = Path(r"C:\SOLIDWORKS Data (3)")
    new = Path(r"C:\SOLIDWORKS Data")

    assert datafolder.rewritten("C:\\SOLIDWORKS Data (3)\\", old, new) == "C:\\SOLIDWORKS Data\\"


def test_rewritten_is_case_insensitive() -> None:
    old = Path(r"C:\SOLIDWORKS Data (3)")
    new = Path(r"C:\SOLIDWORKS Data")

    assert datafolder.rewritten("c:\\solidworks data (3)\\lang", old, new) == (
        "C:\\SOLIDWORKS Data\\lang"
    )


def test_candidates_lists_only_data_folders(tmp_path: Path) -> None:
    make_data_dir(tmp_path, "SOLIDWORKS Data")
    make_data_dir(tmp_path, "SOLIDWORKS Data (1)")
    (tmp_path / "Other folder").mkdir()

    names = [path.name for path in datafolder.candidates(tmp_path)]

    assert names == ["SOLIDWORKS Data", "SOLIDWORKS Data (1)"]


def test_plan_renames_the_folder_in_use(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path / "SOLIDWORKS Data"
    used = make_data_dir(tmp_path, "SOLIDWORKS Data (2)")
    make_data_dir(tmp_path, "SOLIDWORKS Data (3)")
    monkeypatch.setattr(datafolder, "setting_path", lambda version: used)

    plan = datafolder.plan_data_organize(2026, running=False, base=base, root=tmp_path)

    assert plan.blockers == []
    assert plan.in_use == used
    assert plan.rename is True
    assert plan.delete_base is False  # the plain folder does not exist yet
    assert [path.name for path in plan.delete] == ["SOLIDWORKS Data (3)"]


def test_plan_deletes_unused_base_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = make_data_dir(tmp_path, "SOLIDWORKS Data")
    used = make_data_dir(tmp_path, "SOLIDWORKS Data (5)")
    monkeypatch.setattr(datafolder, "setting_path", lambda version: used)

    plan = datafolder.plan_data_organize(2026, running=False, base=base, root=tmp_path)

    assert plan.delete_base is True
    assert plan.rename is True
    assert plan.delete == []


def test_plan_keeps_base_when_it_is_in_use(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = make_data_dir(tmp_path, "SOLIDWORKS Data")
    make_data_dir(tmp_path, "SOLIDWORKS Data (1)")
    monkeypatch.setattr(datafolder, "setting_path", lambda version: base)

    plan = datafolder.plan_data_organize(2026, running=False, base=base, root=tmp_path)

    assert plan.rename is False
    assert plan.delete_base is False
    assert [path.name for path in plan.delete] == ["SOLIDWORKS Data (1)"]


def test_plan_blocks_while_solidworks_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = make_data_dir(tmp_path, "SOLIDWORKS Data")
    monkeypatch.setattr(datafolder, "setting_path", lambda version: base)

    plan = datafolder.plan_data_organize(2026, running=True, base=base, root=tmp_path)

    assert plan.blockers


def test_plan_blocks_without_the_setting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(datafolder, "setting_path", lambda version: None)

    plan = datafolder.plan_data_organize(
        2026, running=False, base=tmp_path / "SOLIDWORKS Data", root=tmp_path
    )

    assert plan.blockers


def test_plan_skips_folders_that_are_not_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = make_data_dir(tmp_path, "SOLIDWORKS Data")
    (tmp_path / "SOLIDWORKS Data (9)").mkdir()
    monkeypatch.setattr(datafolder, "setting_path", lambda version: base)

    plan = datafolder.plan_data_organize(2026, running=False, base=base, root=tmp_path)

    assert plan.delete == []
    assert any("not a data folder" in warning for warning in plan.warnings)


def test_script_moves_and_deletes(tmp_path: Path) -> None:
    plan = datafolder.DataPlan(
        version=2026,
        base=Path(r"C:\SOLIDWORKS Data"),
        in_use=Path(r"C:\SOLIDWORKS Data (5)"),
        delete_base=True,
        rename=True,
        delete=[Path(r"C:\SOLIDWORKS Data (1)")],
    )

    script = datafolder.script_for(plan, tmp_path / "log.txt")

    assert "Move-Item" in script
    assert "C:\\SOLIDWORKS Data (5)" in script
    assert "Remove-Item" in script
    assert "C:\\SOLIDWORKS Data (1)" in script


def test_script_updates_machine_setting(tmp_path: Path) -> None:
    plan = datafolder.DataPlan(
        version=2026,
        base=Path(r"C:\SOLIDWORKS Data"),
        in_use=Path(r"C:\SOLIDWORKS Data (5)"),
        rename=True,
        registry=[
            (
                "HKLM",
                r"Software\SolidWorks\SOLIDWORKS 2026\General",
                "Toolbox Data Location",
                "REG_SZ",
                "C:\\SOLIDWORKS Data (5)\\",
            )
        ],
    )

    script = datafolder.script_for(plan, tmp_path / "log.txt")

    assert "Set-ItemProperty" in script
    assert "Toolbox Data Location" in script
    assert "'C:\\SOLIDWORKS Data\\'" in script
    assert "-Type String" in script


def test_render_plan_when_nothing_to_do() -> None:
    plan = datafolder.DataPlan(version=2026, base=Path(r"C:\SOLIDWORKS Data"))

    assert "already the only data folder" in datafolder.render_plan(plan)


def test_link_names_cover_one_to_nine() -> None:
    names = [path.name for path in datafolder.link_names(Path(r"C:\SOLIDWORKS Data"))]

    assert names == [f"SOLIDWORKS Data ({index})" for index in range(1, 10)]


def test_plan_links_every_number_to_base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = make_data_dir(tmp_path, "SOLIDWORKS Data")
    make_data_dir(tmp_path, "SOLIDWORKS Data (1)")
    monkeypatch.setattr(datafolder, "setting_path", lambda version: base)

    plan = datafolder.plan_data_organize(2026, running=False, base=base, root=tmp_path)

    assert [path.name for path in plan.delete] == ["SOLIDWORKS Data (1)"]
    assert [path.name for path in plan.links] == [
        f"SOLIDWORKS Data ({index})" for index in range(1, 10)
    ]
    assert plan.link_conflicts == []


def test_plan_links_the_number_of_the_renamed_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / "SOLIDWORKS Data"
    used = make_data_dir(tmp_path, "SOLIDWORKS Data (5)")
    monkeypatch.setattr(datafolder, "setting_path", lambda version: used)

    plan = datafolder.plan_data_organize(2026, running=False, base=base, root=tmp_path)

    assert plan.rename is True
    assert base / "x" not in plan.links
    assert used in plan.links  # the number is free after the rename


def test_plan_keeps_foreign_folder_as_link_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = make_data_dir(tmp_path, "SOLIDWORKS Data")
    (tmp_path / "SOLIDWORKS Data (9)").mkdir()
    monkeypatch.setattr(datafolder, "setting_path", lambda version: base)

    plan = datafolder.plan_data_organize(2026, running=False, base=base, root=tmp_path)

    assert tmp_path / "SOLIDWORKS Data (9)" in plan.link_conflicts
    assert tmp_path / "SOLIDWORKS Data (9)" not in plan.links


def test_script_creates_junctions(tmp_path: Path) -> None:
    plan = datafolder.DataPlan(
        version=2026,
        base=Path(r"C:\SOLIDWORKS Data"),
        links=[Path(r"C:\SOLIDWORKS Data (1)")],
    )

    script = datafolder.script_for(plan, tmp_path / "log.txt")

    assert "New-Item -ItemType Junction" in script
    assert "C:\\SOLIDWORKS Data (1)" in script


def test_plan_with_only_links_is_not_empty(tmp_path: Path) -> None:
    plan = datafolder.DataPlan(
        version=2026,
        base=tmp_path / "SOLIDWORKS Data",
        links=[tmp_path / "SOLIDWORKS Data (1)"],
    )

    assert plan.empty is False
    assert plan.needs_admin is True
