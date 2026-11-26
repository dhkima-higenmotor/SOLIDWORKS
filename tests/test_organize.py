"""Tests for :mod:`Solidworks.organize` (planning only; nothing is deleted)."""

from __future__ import annotations

from pathlib import Path

from Solidworks import organize, registry


def product(year: int, name: str | None = None) -> organize.Product:
    return organize.Product(
        code="{11111111-2222-3333-4444-555555555555}",
        name=name or f"SOLIDWORKS {year} SP05.2",
        year=year,
    )


def test_year_in() -> None:
    assert organize._year_in("SOLIDWORKS 2026 SP05.2") == 2026
    assert organize._year_in("SOLIDWORKS Visualize 2025") == 2025
    assert organize._year_in("SOLIDWORKS 도구 2026") == 2026
    assert organize._year_in("SOLIDWORKS Login Manager") is None
    assert organize._year_in("20260-40502-1100-100") is None


def test_product_main_flag() -> None:
    assert product(2026).is_main is True
    assert product(2026, "SOLIDWORKS CAM 2026 SP05.2").is_main is False
    assert product(2026, "SOLIDWORKS eDrawings 2026 SP05.2").is_main is False


def test_build_plan_targets_only_removed_versions(tmp_path: Path) -> None:
    versions = [
        organize.Version(
            year=2025,
            user_key=True,
            machine_key=True,
            programdata=[tmp_path / "PD2025"],
            appdata=[tmp_path / "AD2025"],
            start_menu=[tmp_path / "SM2025"],
            install_folder=tmp_path / "SW2025",
        ),
        organize.Version(
            year=2026,
            products=[product(2026)],
            user_key=True,
            machine_key=True,
            install_folder=tmp_path / "SW2026",
        ),
    ]

    plan = organize.build_plan(versions, {2026}, running=False)

    assert plan.years == [2025]
    assert plan.products == []  # the removed version has no MSI products
    assert [key.label() for key in plan.registry_keys] == [
        r"HKCU\Software\SolidWorks\SOLIDWORKS 2025",
        r"HKLM\Software\SolidWorks\SOLIDWORKS 2025",
    ]
    assert plan.folders == [tmp_path / "PD2025"]
    assert plan.user_folders == [tmp_path / "AD2025"]
    assert plan.start_menu == [tmp_path / "SM2025"]
    assert plan.install_folders == [tmp_path / "SW2025"]
    assert plan.blockers == []


def test_build_plan_keeps_shared_install_folder(tmp_path: Path) -> None:
    shared = tmp_path / "SOLIDWORKS"
    versions = [
        organize.Version(year=2025, install_folder=shared),
        organize.Version(year=2026, install_folder=shared),
    ]

    plan = organize.build_plan(versions, {2026})

    assert plan.install_folders == []
    assert any("shared" in warning for warning in plan.warnings)


def test_build_plan_blocks_while_solidworks_runs() -> None:
    plan = organize.build_plan([organize.Version(year=2026)], {2026}, running=True)

    assert plan.blockers
    assert organize.RUNNING_ERROR in plan.blockers[0]


def test_build_plan_warns_when_nothing_is_kept() -> None:
    plan = organize.build_plan([organize.Version(year=2026)], set())

    assert plan.years == [2026]
    assert any("No version is kept" in warning for warning in plan.warnings)


def test_build_plan_orders_main_product_last() -> None:
    versions = [
        organize.Version(year=2025, products=[product(2025), product(2025, "SOLIDWORKS CAM 2025")])
    ]

    plan = organize.build_plan(versions, {2026})

    assert [item.name for item in plan.products][-1].startswith("SOLIDWORKS 2025")


def test_script_uninstalls_and_cleans(tmp_path: Path) -> None:
    plan = organize.RemovalPlan(
        keep={2026},
        versions=[organize.Version(year=2025)],
        products=[product(2025)],
        registry_keys=[organize.RegistryKey("HKLM", r"Software\SolidWorks\SOLIDWORKS 2025")],
        install_folders=[Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS 2025")],
        folders=[Path(r"C:\ProgramData\SolidWorks\SOLIDWORKS 2025")],
    )

    script = organize.script_for(plan, tmp_path / "log.txt")

    assert "msiexec.exe" in script
    assert "'/x', '{11111111-2222-3333-4444-555555555555}'" in script
    assert r"HKLM:\Software\SolidWorks\SOLIDWORKS 2025" in script
    assert r"C:\ProgramData\SolidWorks\SOLIDWORKS 2025" in script
    assert "Remove-Item" in script


def test_script_escapes_single_quotes(tmp_path: Path) -> None:
    plan = organize.RemovalPlan(
        keep={2026},
        versions=[organize.Version(year=2025)],
        folders=[Path("C:/data/O'Brien/SOLIDWORKS 2025")],
    )

    script = organize.script_for(plan, tmp_path / "log.txt")

    assert "O''Brien" in script


def test_execute_refuses_while_running() -> None:
    plan = organize.build_plan([organize.Version(year=2026)], {2026}, running=True)

    report = organize.execute(plan)

    assert not report.ok
    assert organize.RUNNING_ERROR in report.failures[0]


def test_execute_with_nothing_to_remove() -> None:
    plan = organize.build_plan([organize.Version(year=2026, products=[product(2026)])], {2026})

    report = organize.execute(plan)

    assert report.ok
    assert report.steps == []


def test_render_plan_mentions_removed_version() -> None:
    versions = [organize.Version(year=2025, user_key=True), organize.Version(year=2026)]

    text = organize.render_plan(organize.build_plan(versions, {2026}))

    assert "SOLIDWORKS 2025" in text
    assert "HKCU" in text


def test_render_plan_when_nothing_to_remove() -> None:
    plan = organize.build_plan([organize.Version(year=2026)], {2026})

    assert "Nothing to remove" in organize.render_plan(plan)


def test_registry_delete_key_missing() -> None:
    assert registry.delete_key(r"Software\SolidWorks\SOLIDWORKS 1900") is False


def test_plan_keep_latest_keeps_newest_installed_and_removes_older() -> None:
    versions = [
        organize.Version(year=2024, products=[product(2024)], user_key=True),
        organize.Version(year=2025, products=[product(2025)], user_key=True),
        organize.Version(year=2026, products=[product(2026)], user_key=True),
    ]
    keep_year, plan = organize.plan_keep_latest(versions=versions, running=False)
    assert keep_year == 2026
    assert plan is not None
    assert plan.years == [2024, 2025]


def test_plan_keep_latest_ignores_newer_leftover_when_picking_kept_version() -> None:
    versions = [
        organize.Version(year=2025, products=[product(2025)], user_key=True),
        organize.Version(year=2026, user_key=True),  # leftover (no MSI products)
    ]
    keep_year, plan = organize.plan_keep_latest(versions=versions, running=False)
    assert keep_year == 2025
    assert plan is not None
    assert plan.years == [2026]


def test_plan_keep_latest_returns_none_for_single_or_uninstalled() -> None:
    single = [organize.Version(year=2026, products=[product(2026)])]
    assert organize.plan_keep_latest(versions=single, running=False) == (None, None)
    leftovers_only = [
        organize.Version(year=2025, user_key=True),
        organize.Version(year=2026, user_key=True),
    ]
    assert organize.plan_keep_latest(versions=leftovers_only, running=False) == (None, None)
