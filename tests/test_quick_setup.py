"""Tests for Quick Setup unattended orchestration and CLI wiring."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from Solidworks import (
    backup,
    cli,
    environment,
    fonts,
    organize,
    quick_setup,
    restore,
    smartcad,
    solidworks,
)
from Solidworks.paths import RepoLayout


def _make_layout(tmp_path: Path) -> RepoLayout:
    (tmp_path / "templates").mkdir(parents=True, exist_ok=True)
    (tmp_path / "Fonts_TrueType").mkdir(parents=True, exist_ok=True)
    return RepoLayout(root=tmp_path)


def _fake_env(root: Path, sw_version: int | None = 2026) -> environment.Environment:
    return environment.Environment(
        hostname="TEST-PC",
        user="tester",
        user_home=Path(r"C:\Users\tester"),
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=sw_version,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS") if sw_version else None,
        sw_data=Path(r"C:\SOLIDWORKS Data") if sw_version else None,
        repo_root=root,
        platform="Windows-11",
        python="3.12",
    )


def _fake_sw_backup(root: Path, sw_version: int = 2026) -> backup.Backup:
    return backup.Backup(
        path=root / "backups" / "standard",
        manifest={
            "label": "Team Standard 2026",
            "created": "2026-11-27T00:00:00+09:00",
            "environment": {"sw_version": sw_version},
        },
        tree={"path": "Software\\SolidWorks", "values": {}, "keys": {}},
    )


def _fake_sc_backup(root: Path) -> smartcad.Backup:
    return smartcad.Backup(
        path=root / "SmartCAD" / "backups" / "standard",
        manifest={
            "label": "SmartCAD Standard",
            "product": "SmartCAD 2026 Professional x64",
            "version": 2026,
        },
    )


def _fake_sc_product(root: Path, *, create_dir: bool = True) -> smartcad.Product:
    data_dir = root / "sc_data"
    if create_dir:
        data_dir.mkdir(parents=True, exist_ok=True)
    return smartcad.Product(
        name="SmartCAD 2026 Professional x64",
        version=2026,
        edition="Professional x64",
        data_dir=data_dir,
        registry_key=r"Software\SOFTLOID\SmartCAD 2026 Professional x64",
        install_dir=root / "sc_install",
    )


def _patch_happy_path(monkeypatch, layout: RepoLayout) -> dict[str, object]:
    order: list[str] = []
    calls: dict[str, object] = {"order": order}
    env = _fake_env(layout.root)
    sw_std = _fake_sw_backup(layout.root)
    sc_std = _fake_sc_backup(layout.root)
    sc_prod = _fake_sc_product(layout.root)

    # SOLIDWORKS mocks
    monkeypatch.setattr(backup, "team_standard", lambda _root: sw_std)
    monkeypatch.setattr(environment, "detect", lambda _root: env)
    monkeypatch.setattr(solidworks, "is_running", lambda: False)
    monkeypatch.setattr(solidworks, "needs_first_run", lambda _v: False)
    monkeypatch.setattr(organize, "plan_keep_latest", lambda **_kw: (None, None))

    plan = restore.Plan(
        ops=[
            restore.Op(
                "Software\\SolidWorks\\SOLIDWORKS 2026\\General", "A", "REG_SZ", "1", None, "create"
            ),
            restore.Op(
                "Software\\SolidWorks\\SOLIDWORKS 2026\\General", "B", "REG_SZ", "2", "1", "update"
            ),
            restore.Op(
                "Software\\SolidWorks\\SOLIDWORKS 2026\\General", "C", "REG_SZ", "3", "3", "same"
            ),
        ],
        source_version=2026,
        target_version=2026,
        version_map={2026: 2026},
    )
    monkeypatch.setattr(restore, "plan_restore", lambda *_a, **_kw: plan)

    def fake_sw_create(*_a, **_kw):
        order.append("backup_solidworks")
        return SimpleNamespace(path=layout.root / "backups" / "pre-qs", value_count=9332)

    def fake_sw_exec(_p):
        order.append("restore_solidworks")
        return restore.ExecuteResult(written=2, failed=0)

    monkeypatch.setattr(backup, "create", fake_sw_create)
    monkeypatch.setattr(restore, "execute", fake_sw_exec)
    monkeypatch.setattr(restore, "verify_paths", lambda _p: [])
    monkeypatch.setattr(restore, "collect_advisories", lambda _p, _t: [])

    # Fonts mocks
    fake_font = fonts.FontFile(
        path=layout.fonts_truetype / "Test.ttf",
        name="Test.ttf",
        size=1024,
        sha256="abc",
        family="Test",
        style="Regular",
        kind="TrueType",
    )
    font_status = fonts.FontStatus(
        font=fake_font,
        target=layout.root / "installed" / "Test.ttf",
        copy=True,
        registry_action="register",
    )
    font_plan = fonts.FontPlan(
        source=layout.fonts_truetype,
        destination=layout.root / "installed",
        statuses=[font_status],
    )
    monkeypatch.setattr(fonts, "build_plan", lambda *_a, **_kw: font_plan)

    def fake_fonts_exec(_p, on_log=None):
        order.append("install_fonts")
        return fonts.FontReport(copied=[font_status], registered=[font_status])

    monkeypatch.setattr(fonts, "execute", fake_fonts_exec)

    # SmartCAD mocks
    monkeypatch.setattr(smartcad, "is_installed", lambda: True)
    monkeypatch.setattr(smartcad, "current_product", lambda: sc_prod)
    monkeypatch.setattr(smartcad, "team_standard", lambda _root: sc_std)
    monkeypatch.setattr(smartcad, "is_running", lambda: False)

    def fake_sc_create(*_a, **_kw):
        order.append("backup_smartcad")
        return SimpleNamespace(
            path=layout.root / "SmartCAD" / "backups" / "pre-qs",
            file_count=33,
            value_count=1890,
        )

    def fake_sc_plan(_src, **kwargs):
        calls["smartcad_plan_kwargs"] = kwargs
        return smartcad.RestorePlan(
            backup=sc_std,
            product=sc_prod,
            source_registry_key=sc_prod.registry_key,
            registry_tree={"path": sc_prod.registry_key, "values": {}, "keys": {}},
            files=[(layout.root / "a", sc_prod.data_dir / "a")],
            value_count=120,
            key_count=10,
            source_profile="dhkma",
            target_profile="tester",
        )

    def fake_sc_exec(_plan, **kwargs):
        order.append("restore_smartcad")
        calls["smartcad_exec_kwargs"] = kwargs
        return smartcad.RestoreReport(files=1, values=120, text_files=1, remapped_values=5)

    monkeypatch.setattr(smartcad, "create", fake_sc_create)
    monkeypatch.setattr(smartcad, "plan_restore", fake_sc_plan)
    monkeypatch.setattr(smartcad, "execute", fake_sc_exec)
    monkeypatch.setattr(smartcad, "verify_paths", lambda _p: [])
    return calls


def test_quick_setup_happy_path_backs_up_before_restoring(tmp_path: Path, monkeypatch) -> None:
    layout = _make_layout(tmp_path)
    calls = _patch_happy_path(monkeypatch, layout)

    events: list[quick_setup.ProgressEvent] = []
    report = quick_setup.run_quick_setup(layout, on_event=events.append)

    assert report.overall_status == quick_setup.STATUS_OK
    assert report.ok
    assert [step.key for step in report.steps] == [
        quick_setup.STEP_BACKUP,
        quick_setup.STEP_SOLIDWORKS,
        quick_setup.STEP_FONTS,
        quick_setup.STEP_SMARTCAD,
    ]
    assert all(step.status == quick_setup.STATUS_OK for step in report.steps)
    # Both SOLIDWORKS and SmartCAD backups happen BEFORE any restore or font install
    assert calls["order"] == [
        "backup_solidworks",
        "backup_smartcad",
        "restore_solidworks",
        "install_fonts",
        "restore_smartcad",
    ]
    # SmartCAD skips redundant font installation because Step 3 handles Add Fonts
    assert calls["smartcad_plan_kwargs"]["install_fonts"] is False
    assert calls["smartcad_exec_kwargs"]["install_fonts"] is False

    kinds = [event.kind for event in events]
    assert kinds.count("step_start") == 4
    assert kinds.count("step_done") == 4
    assert kinds[-1] == "done"

    summary = report.format_summary()
    assert "Quick Setup complete" in summary
    assert "Backup" in summary
    assert "SOLIDWORKS" in summary
    assert "Add Fonts" in summary
    assert "SmartCAD" in summary
    assert "Next step: restart SOLIDWORKS" in summary


def test_quick_setup_skips_smartcad_when_not_installed(tmp_path: Path, monkeypatch) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    monkeypatch.setattr(smartcad, "is_installed", lambda: False)

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    assert by_key[quick_setup.STEP_BACKUP].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SOLIDWORKS].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_FONTS].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SMARTCAD].status == quick_setup.STATUS_SKIPPED
    assert report.overall_status == quick_setup.STATUS_OK
    assert "1 skipped" in report.headline()


def test_quick_setup_backup_skipped_when_no_existing_settings(tmp_path: Path, monkeypatch) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    monkeypatch.setattr(
        environment, "detect", lambda _root: _fake_env(layout.root, sw_version=None)
    )
    monkeypatch.setattr(smartcad, "is_installed", lambda: False)

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    assert by_key[quick_setup.STEP_BACKUP].status == quick_setup.STATUS_SKIPPED
    assert by_key[quick_setup.STEP_SOLIDWORKS].status == quick_setup.STATUS_SKIPPED
    assert by_key[quick_setup.STEP_FONTS].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SMARTCAD].status == quick_setup.STATUS_SKIPPED
    assert report.overall_status == quick_setup.STATUS_OK


def test_quick_setup_solidworks_already_up_to_date(tmp_path: Path, monkeypatch) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    same_plan = restore.Plan(
        ops=[
            restore.Op(
                "Software\\SolidWorks\\SOLIDWORKS 2026\\General", "C", "REG_SZ", "3", "3", "same"
            )
        ],
        source_version=2026,
        target_version=2026,
        version_map={2026: 2026},
    )
    monkeypatch.setattr(restore, "plan_restore", lambda *_a, **_kw: same_plan)

    called_execute = False

    def fail_if_called(*_a, **_kw):
        nonlocal called_execute
        called_execute = True
        return restore.ExecuteResult()

    monkeypatch.setattr(restore, "execute", fail_if_called)

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    assert by_key[quick_setup.STEP_BACKUP].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SOLIDWORKS].status == quick_setup.STATUS_OK
    assert "Already up to date" in by_key[quick_setup.STEP_SOLIDWORKS].summary
    assert called_execute is False


def test_quick_setup_runs_solidworks_first_run_automatically(tmp_path: Path, monkeypatch) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)

    init_called: list[int] = []
    monkeypatch.setattr(solidworks, "needs_first_run", lambda _v: True)

    def fake_init(version: int, on_log=None):
        init_called.append(version)
        if on_log:
            on_log("initialized")
        return True, "ok"

    monkeypatch.setattr(solidworks, "initialize_first_run", fake_init)

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    assert init_called == [2026]
    assert by_key[quick_setup.STEP_SOLIDWORKS].status == quick_setup.STATUS_OK


def test_quick_setup_warns_when_apps_running_and_still_installs_fonts(
    tmp_path: Path, monkeypatch
) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    monkeypatch.setattr(solidworks, "is_running", lambda: True)
    monkeypatch.setattr(smartcad, "is_running", lambda: True)

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    assert by_key[quick_setup.STEP_BACKUP].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SOLIDWORKS].status == quick_setup.STATUS_WARNING
    assert by_key[quick_setup.STEP_FONTS].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SMARTCAD].status == quick_setup.STATUS_WARNING
    assert report.overall_status == quick_setup.STATUS_WARNING


def test_quick_setup_isolates_step_failures(tmp_path: Path, monkeypatch) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    monkeypatch.setattr(backup, "team_standard", lambda _root: None)

    def boom(*_a, **_kw):
        raise RuntimeError("unexpected boom")

    monkeypatch.setattr(smartcad, "plan_restore", boom)

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    assert by_key[quick_setup.STEP_BACKUP].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SOLIDWORKS].status == quick_setup.STATUS_FAILED
    assert by_key[quick_setup.STEP_FONTS].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SMARTCAD].status == quick_setup.STATUS_FAILED
    assert "unexpected boom" in by_key[quick_setup.STEP_SMARTCAD].summary
    assert report.overall_status == quick_setup.STATUS_FAILED


def test_quick_setup_blocks_large_version_gap(tmp_path: Path, monkeypatch) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    monkeypatch.setattr(
        environment, "detect", lambda _root: _fake_env(layout.root, sw_version=2024)
    )

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    assert by_key[quick_setup.STEP_SOLIDWORKS].status == quick_setup.STATUS_FAILED
    assert "Version gap too large" in by_key[quick_setup.STEP_SOLIDWORKS].summary
    assert by_key[quick_setup.STEP_FONTS].status == quick_setup.STATUS_OK
    assert by_key[quick_setup.STEP_SMARTCAD].status == quick_setup.STATUS_OK


def test_quick_setup_missing_paths_produce_warning(tmp_path: Path, monkeypatch) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    monkeypatch.setattr(
        restore,
        "verify_paths",
        lambda _p: [restore.PathIssue("Key", "Templates", r"D:\missing\templates")],
    )

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    assert by_key[quick_setup.STEP_SOLIDWORKS].status == quick_setup.STATUS_WARNING
    assert "1 missing path(s)" in by_key[quick_setup.STEP_SOLIDWORKS].summary
    assert any("Templates" in w for w in by_key[quick_setup.STEP_SOLIDWORKS].warnings)
    assert report.overall_status == quick_setup.STATUS_WARNING


def test_cli_quick_setup_returns_zero_on_ok(tmp_path: Path, monkeypatch, capsys) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    monkeypatch.setattr(cli.RepoLayout, "discover", classmethod(lambda cls: layout))

    code = cli.main(["quick-setup"])
    captured = capsys.readouterr()

    assert code == 0
    assert "Quick Setup complete" in captured.out
    assert "Backup" in captured.out
    assert "SOLIDWORKS" in captured.out
    assert "Add Fonts" in captured.out
    assert "SmartCAD" in captured.out


def test_cli_quick_setup_returns_one_on_failure(tmp_path: Path, monkeypatch, capsys) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    monkeypatch.setattr(backup, "team_standard", lambda _root: None)
    monkeypatch.setattr(cli.RepoLayout, "discover", classmethod(lambda cls: layout))

    code = cli.main(["quick-setup"])
    captured = capsys.readouterr()

    assert code == 1
    assert "Quick Setup finished with errors" in captured.out


def test_quick_setup_smartcad_admin_protected_leftover_stays_ok(
    tmp_path: Path, monkeypatch
) -> None:
    layout = _make_layout(tmp_path)
    _patch_happy_path(monkeypatch, layout)
    protected = Path(r"C:\ProgramData\SOFTLOID\alice\SmartCAD2026x64")

    monkeypatch.setattr(
        smartcad,
        "execute",
        lambda _plan, **_kw: smartcad.RestoreReport(
            files=33,
            values=1840,
            remapped_values=50,
            cleaned_dirs=2,
            cleaned_keys=1,
            admin_cleanup_skipped=[protected],
        ),
    )

    report = quick_setup.run_quick_setup(layout)

    by_key = {step.key: step for step in report.steps}
    sc_step = by_key[quick_setup.STEP_SMARTCAD]
    assert report.overall_status == quick_setup.STATUS_OK
    assert sc_step.status == quick_setup.STATUS_OK
    assert sc_step.errors == []
    assert "1 admin-protected folder(s) skipped" in sc_step.summary
    assert any(str(protected) in d for d in sc_step.details)
    assert any("Remove-Item -LiteralPath" in d for d in sc_step.details)
