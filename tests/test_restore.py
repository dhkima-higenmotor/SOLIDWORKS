"""Restore plan / execution tests (registry reads are replaced)."""

from __future__ import annotations

from pathlib import Path

import pytest

from Solidworks import registry, restore
from Solidworks.backup import Backup
from Solidworks.environment import Environment


def make_env(repo: str = r"C:\work\SW", year: int = 2026) -> Environment:
    return Environment(
        hostname="NEWPC",
        user="kim",
        user_home=Path(r"C:\Users\kim"),
        repo_root=Path(repo),
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=year,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
    )


def make_backup(tmp_path: Path, year: int = 2026, repo: str = r"D:\github\SOLIDWORKS") -> Backup:
    manifest = {
        "schema": 1,
        "created": "2026-11-26T16:00:00+09:00",
        "label": "test",
        "environment": {
            "hostname": "OLDPC",
            "user": "dhkima",
            "user_home": r"C:\Users\dhkima",
            "repo_root": repo,
            "programdata": r"C:\ProgramData\SolidWorks",
            "sw_version": year,
            "sw_install": r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
            "platform": "Windows",
            "python": "3.12",
        },
        "stats": {"keys": 2, "values": 2},
    }
    year_key = f"SOLIDWORKS {year}"
    tree = {
        "path": r"Software\SolidWorks",
        "values": {},
        "keys": {
            year_key: {
                "path": rf"Software\SolidWorks\{year_key}",
                "values": {
                    "Document Template Folders": {
                        "type": "REG_SZ",
                        "data": repo
                        + r"\templates;C:\ProgramData\SolidWorks\SOLIDWORKS "
                        + str(year)
                        + r"\templates",
                    }
                },
                "keys": {
                    "Document Templates": {
                        "path": rf"Software\SolidWorks\{year_key}\Document Templates",
                        "values": {
                            "Default Part template": {
                                "type": "REG_SZ",
                                "data": repo + r"\templates\HIGEN_PRT.prtdot",
                            }
                        },
                        "keys": {},
                    },
                    "Recent File List": {
                        "path": rf"Software\SolidWorks\{year_key}\Recent File List",
                        "values": {"File1": {"type": "REG_SZ", "data": "C:\\a\\b.sldprt"}},
                        "keys": {},
                    },
                },
            }
        },
    }
    return Backup(path=tmp_path, manifest=manifest, tree=tree)


@pytest.fixture(autouse=True)
def empty_target_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(restore.registry, "dump_values", lambda path, hive=None: {})


class _NoFixer:
    """Auto-fix stub: finds nothing, so remapping tests stay deterministic."""

    def find(self, text: str):
        return None, ""


@pytest.fixture(autouse=True)
def disable_auto_fix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(restore.suggest, "PathFixer", lambda target: _NoFixer())


class _MappingFixer:
    def __init__(self, mapping: dict[str, Path]) -> None:
        self.mapping = mapping

    def find(self, text: str):
        found = self.mapping.get(text)
        return (found, "stub") if found is not None else (None, "")


def test_retarget_key_rewrites_version_node() -> None:
    assert restore.retarget_key(r"Software\SolidWorks\SOLIDWORKS 2026\General", 2026, 2025) == (
        r"Software\SolidWorks\SOLIDWORKS 2025\General"
    )
    # Same version: unchanged
    assert restore.retarget_key(r"Software\SolidWorks\SOLIDWORKS 2026", 2026, 2026) == (
        r"Software\SolidWorks\SOLIDWORKS 2026"
    )


def test_is_volatile_matches_key_segments() -> None:
    assert restore.is_volatile(r"Software\SolidWorks\SOLIDWORKS 2026\Recent File List")
    assert restore.is_volatile(r"Software\SolidWorks\SOLIDWORKS 2026\Licenses")
    assert restore.is_volatile(r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences") is False


def test_plan_restore_remaps_paths_for_other_pc(tmp_path: Path) -> None:
    plan = restore.plan_restore(make_backup(tmp_path), make_env())
    assert plan.counts()["create"] == 2
    values = {op.name: op.new for op in plan.ops}
    assert values["Document Template Folders"] == (
        r"C:\work\SW\templates;C:\ProgramData\SolidWorks\SOLIDWORKS 2026\templates"
    )
    assert values["Default Part template"] == r"C:\work\SW\templates\HIGEN_PRT.prtdot"


def test_plan_restore_skips_volatile_keys(tmp_path: Path) -> None:
    plan = restore.plan_restore(make_backup(tmp_path), make_env())
    assert all("Recent File List" not in op.key for op in plan.ops)


def test_plan_restore_can_include_volatile(tmp_path: Path) -> None:
    plan = restore.plan_restore(make_backup(tmp_path), make_env(), include_volatile=True)
    assert any("Recent File List" in op.key for op in plan.ops)


def test_plan_restore_retargets_version(tmp_path: Path) -> None:
    plan = restore.plan_restore(make_backup(tmp_path, year=2026), make_env(year=2025))
    assert all("SOLIDWORKS 2025" in op.key for op in plan.ops)
    assert plan.version_note().startswith("SOLIDWORKS 2026 -> 2025")


def test_plan_restore_detects_identical_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = make_backup(tmp_path, repo=r"C:\work\SW")
    monkeypatch.setattr(
        restore.registry,
        "dump_values",
        lambda path, hive=None: {
            "Document Template Folders": {
                "type": "REG_SZ",
                "data": r"C:\work\SW\templates;C:\ProgramData\SolidWorks\SOLIDWORKS 2026\templates",
            }
        },
    )
    plan = restore.plan_restore(backup, make_env())
    same = [op for op in plan.ops if op.kind == "same"]
    assert len(same) == 1
    assert same[0].name == "Document Template Folders"


def test_plan_restore_reports_unmappable_paths(tmp_path: Path) -> None:
    backup = make_backup(tmp_path)
    backup.tree["keys"]["SOLIDWORKS 2026"]["keys"]["ExtReferences"] = {
        "path": r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences",
        "values": {
            "Content Manager Folders": {
                "type": "REG_SZ",
                "data": r"Z:\unknown\library",
            }
        },
        "keys": {},
    }
    plan = restore.plan_restore(backup, make_env())
    assert plan.has_warnings
    assert plan.unresolved[0].path == r"Z:\unknown\library"


def test_plan_restore_options_scope_excludes_other_keys(tmp_path: Path) -> None:
    backup = make_backup(tmp_path)
    backup.tree["keys"]["AllowList"] = {
        "path": r"Software\SolidWorks\AllowList",
        "values": {"Trusted": {"type": "REG_SZ", "data": r"C:\trusted"}},
        "keys": {},
    }
    all_plan = restore.plan_restore(backup, make_env())
    option_plan = restore.plan_restore(backup, make_env(), scope=restore.SCOPE_OPTIONS)
    assert any("AllowList" in op.key for op in all_plan.ops)
    assert all("SOLIDWORKS" in op.key for op in option_plan.ops)
    assert option_plan.scope == restore.SCOPE_OPTIONS


def make_multiversion_backup(tmp_path: Path) -> Backup:
    """Backup of a PC where SOLIDWORKS 2025 and 2026 are both installed."""

    def node(year: int) -> dict:
        root = rf"Software\SolidWorks\SOLIDWORKS {year}"
        return {
            "path": root,
            "values": {},
            "keys": {
                "ExtReferences": {
                    "path": root + r"\ExtReferences",
                    "values": {
                        "Content Manager Folders": {"type": "REG_SZ", "data": r"D:\old\LIB"}
                    },
                    "keys": {},
                }
            },
        }

    backup = make_backup(tmp_path)
    backup.tree["keys"]["SOLIDWORKS 2025"] = node(2025)
    backup.tree["keys"]["SOLIDWORKS 2026"] = node(2026)
    backup.tree["keys"]["AllowList"] = {
        "path": r"Software\SolidWorks\AllowList",
        "values": {"Trusted": {"type": "REG_SZ", "data": r"C:\trusted"}},
        "keys": {},
    }
    return backup


def test_version_map_applies_newest_and_skips_missing(tmp_path: Path) -> None:
    from Solidworks import options

    backup = make_multiversion_backup(tmp_path)
    plan = restore.plan_restore(backup, make_env(year=2026))
    # Only 2026 is installed here, so the 2025 tree is skipped
    assert plan.version_map == {2026: 2026, 2025: None}
    assert plan.skipped_versions == {2025: "not installed on this PC"}
    assert all(options.version_of(op.key) == 2026 for op in plan.ops if "\\SOLIDWORKS" in op.key)


def test_options_scope_restores_every_installed_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from Solidworks import options

    monkeypatch.setattr(restore.solidworks, "installed_versions", lambda: [2025, 2026])
    backup = make_multiversion_backup(tmp_path)
    plan = restore.plan_restore(backup, make_env(year=2026), scope=restore.SCOPE_OPTIONS)
    versions = {options.version_of(op.key) for op in plan.ops}
    # 2026 -> 2026 and 2025 -> 2025: no version tree is dropped by the scope filter
    assert versions == {2025, 2026}
    assert plan.skipped_versions == {}


def test_older_version_is_mapped_to_newest_when_only_newest_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from Solidworks import options

    monkeypatch.setattr(restore.solidworks, "installed_versions", lambda: [2025])
    backup = make_backup(tmp_path, year=2026)  # 2026-only source
    plan = restore.plan_restore(backup, make_env(year=2025))
    assert plan.version_map == {2026: 2025}
    assert plan.version_note() == "SOLIDWORKS 2026 -> 2025"
    assert all(options.version_of(op.key) == 2025 for op in plan.ops if "\\SOLIDWORKS" in op.key)


def test_execute_writes_only_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[tuple[str, str, str]] = []

    def fake_write(path: str, name: str, type_name: str, data: object, hive=None) -> None:
        written.append((path, name, type_name))

    monkeypatch.setattr(restore.registry, "write_typed_value", fake_write)
    backup = make_backup(tmp_path)
    monkeypatch.setattr(
        restore.registry,
        "dump_values",
        lambda path, hive=None: {
            "Document Template Folders": {
                "type": "REG_SZ",
                "data": r"C:\work\SW\templates;C:\ProgramData\SolidWorks\SOLIDWORKS 2026\templates",
            }
        },
    )
    plan = restore.plan_restore(backup, make_env())
    result = restore.execute(plan)
    assert result.written == 1
    assert result.failed == 0
    assert written[0][1] == "Default Part template"
    assert registry.TEXT_TYPES  # module constant is available


def test_plan_auto_fixes_missing_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fixed = tmp_path / "LIB"
    fixed.mkdir()
    monkeypatch.setattr(
        restore.suggest, "PathFixer", lambda target: _MappingFixer({r"Z:\old\LIB": fixed})
    )
    backup = make_backup(tmp_path)
    backup.tree["keys"]["SOLIDWORKS 2026"]["values"]["Document Template Folders"] = {
        "type": "REG_SZ",
        "data": r"Z:\old\LIB",
    }

    plan = restore.plan_restore(backup, make_env())

    assert len(plan.auto_fixes) == 1
    fix = plan.auto_fixes[0]
    assert fix.old == r"Z:\old\LIB"
    assert fix.new == str(fixed)
    assert {op.name: op.new for op in plan.ops}["Document Template Folders"] == str(fixed)
    assert plan.unresolved == []
    assert "Auto-fixed 1" in plan.summary()


def test_plan_without_fix_keeps_unresolved(tmp_path: Path) -> None:
    backup = make_backup(tmp_path)
    backup.tree["keys"]["SOLIDWORKS 2026"]["values"]["Document Template Folders"] = {
        "type": "REG_SZ",
        "data": r"Z:\old\LIB",
    }

    plan = restore.plan_restore(backup, make_env(), fix_paths=False)

    assert plan.auto_fixes == []
    assert plan.unresolved[0].path == r"Z:\old\LIB"


def test_verify_paths_reports_missing_and_skips_same(tmp_path: Path) -> None:
    existing = tmp_path / "here"
    existing.mkdir()
    missing = tmp_path / "gone"

    plan = restore.Plan(
        ops=[
            restore.Op("key", "create", "REG_SZ", f"{existing};{missing}", None, "create"),
            restore.Op("key", "same", "REG_SZ", str(missing), None, "same"),
            restore.Op("key", "not-a-path", "REG_SZ", "1", None, "create"),
        ]
    )

    issues = restore.verify_paths(plan)
    assert [issue.path for issue in issues] == [str(missing)]
    with_same = restore.verify_paths(plan, include_same=True)
    assert [issue.path for issue in with_same] == [str(missing), str(missing)]


def test_verify_paths_checks_star_delimited_lists(tmp_path: Path) -> None:
    existing = tmp_path / "ANSI.swstd"
    existing.write_text("ok", encoding="utf-8")
    missing = tmp_path / "ISO.swstd"
    plan = restore.Plan(
        ops=[
            restore.Op(
                "key",
                "PreviousSelectedSWSTDList",
                "REG_SZ",
                f"{existing}*{missing}",
                None,
                "create",
            ),
            restore.Op(
                "key",
                "SolidWorks Journal Folders",
                "REG_SZ",
                r"C:\Users\CURRENT_USER\AppData\Roaming\SolidWorks\SOLIDWORKS 2026",
                None,
                "create",
            ),
        ]
    )
    issues = restore.verify_paths(plan)
    assert [issue.path for issue in issues] == [str(missing)]


def test_plan_restore_infers_and_remaps_sw_data_for_legacy_manifest(tmp_path: Path) -> None:
    backup = make_backup(tmp_path)
    backup.tree["keys"]["SOLIDWORKS 2026"]["keys"]["General"] = {
        "path": r"Software\SolidWorks\SOLIDWORKS 2026\General",
        "values": {
            "Toolbox Data Location": {"type": "REG_SZ", "data": "C:\\SOLIDWORKS Data\\"},
        },
        "keys": {},
    }
    target = Environment(
        hostname="NEWPC",
        user="kim",
        user_home=Path(r"C:\Users\kim"),
        repo_root=Path(r"C:\work\SW"),
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
        sw_data=Path(r"C:\SOLIDWORKS Data (2)"),
    )
    plan = restore.plan_restore(backup, target)
    values = {op.name: op.new for op in plan.ops}
    assert values["Toolbox Data Location"] == "C:\\SOLIDWORKS Data (2)\\"
    assert any(rule.kind == "sw_data" and rule.active for rule in plan.rules)


def test_plan_restore_retargets_addin_version_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(restore.solidworks, "installed_versions", lambda: [2025])
    backup = make_backup(tmp_path, year=2026)
    backup.tree["keys"]["SOLIDWORKS CAM"] = {
        "path": r"Software\SolidWorks\SOLIDWORKS CAM",
        "values": {},
        "keys": {
            "2026": {
                "path": r"Software\SolidWorks\SOLIDWORKS CAM\2026",
                "values": {
                    "CWDataPath": {
                        "type": "REG_SZ",
                        "data": r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS CAM 2026\\",
                    }
                },
                "keys": {},
            },
            "EDMApp 2026": {
                "path": r"Software\SolidWorks\SOLIDWORKS CAM\EDMApp 2026",
                "values": {"Flag": {"type": "REG_DWORD", "data": 1}},
                "keys": {},
            },
        },
    }
    plan = restore.plan_restore(backup, make_env(year=2025))
    by_key = {(op.key, op.name): op.new for op in plan.ops}
    assert (r"Software\SolidWorks\SOLIDWORKS CAM\2025", "CWDataPath") in by_key
    assert (
        by_key[(r"Software\SolidWorks\SOLIDWORKS CAM\2025", "CWDataPath")]
        == r"C:\ProgramData\SolidWorks\SOLIDWORKS CAM 2025\\"
    )
    assert (r"Software\SolidWorks\SOLIDWORKS CAM\EDMApp 2025", "Flag") in by_key


def test_plan_restore_uses_per_version_remapper_for_multiversion_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(restore.solidworks, "installed_versions", lambda: [2024, 2026])
    backup = make_backup(tmp_path, year=2025)
    backup.tree["keys"] = {
        "SOLIDWORKS 2024": {
            "path": r"Software\SolidWorks\SOLIDWORKS 2024",
            "values": {
                "Templates": {
                    "type": "REG_SZ",
                    "data": r"C:\ProgramData\SolidWorks\SOLIDWORKS 2024\templates",
                }
            },
            "keys": {},
        },
        "SOLIDWORKS 2025": {
            "path": r"Software\SolidWorks\SOLIDWORKS 2025",
            "values": {
                "Templates": {
                    "type": "REG_SZ",
                    "data": r"C:\ProgramData\SolidWorks\SOLIDWORKS 2025\templates",
                }
            },
            "keys": {},
        },
    }
    plan = restore.plan_restore(backup, make_env(year=2026))
    assert plan.version_map == {2025: 2026, 2024: 2024}
    by_key = {(op.key, op.name): op.new for op in plan.ops}
    assert (
        by_key[(r"Software\SolidWorks\SOLIDWORKS 2024", "Templates")]
        == r"C:\ProgramData\SolidWorks\SOLIDWORKS 2024\templates"
    )
    assert (
        by_key[(r"Software\SolidWorks\SOLIDWORKS 2026", "Templates")]
        == r"C:\ProgramData\SolidWorks\SOLIDWORKS 2026\templates"
    )


def test_installed_versions_falls_back_to_hklm(monkeypatch: pytest.MonkeyPatch) -> None:
    from Solidworks import solidworks

    def fake_list_versions(hive=None):
        if hive is None:
            return []
        return [2026]

    monkeypatch.setattr(solidworks.registry, "list_versions", fake_list_versions)
    assert solidworks.installed_versions() == [2026]


def test_is_running_handles_non_utf8_tasklist_output(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from Solidworks import solidworks

    # Simulate Korean CP949 "정보: ..." output when SLDWORKS.exe is not running
    monkeypatch.setattr(solidworks.sys, "platform", "win32")
    monkeypatch.setattr(
        solidworks.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout=b"\xc1\xa4\xba\xb8: no tasks\r\n"),
    )
    assert solidworks.is_running() is False

    monkeypatch.setattr(
        solidworks.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout=b"SLDWORKS.exe  1234 Console\r\n"),
    )
    assert solidworks.is_running() is True


def test_active_versions_ignores_leftover_hkcu_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from Solidworks import solidworks

    real_2025 = tmp_path / "SW2025"
    real_2025.mkdir()
    (real_2025 / solidworks.EXE_NAME).write_bytes(b"")

    monkeypatch.setattr(solidworks, "installed_versions", lambda: [2025, 2026])
    monkeypatch.setattr(
        solidworks,
        "_machine_install_folder",
        lambda year: real_2025 if year == 2025 else None,
    )
    assert solidworks.active_versions() == [2025]
    found = solidworks.find_installation()
    assert found is not None
    assert found.version == 2025
    assert found.folder == real_2025


def test_plan_restore_accepts_explicit_target_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from Solidworks import solidworks

    sw2024_dir = tmp_path / "SOLIDWORKS Corp" / "SOLIDWORKS 2024"
    sw2024_dir.mkdir(parents=True)
    (sw2024_dir / solidworks.EXE_NAME).write_bytes(b"")

    monkeypatch.setattr(restore.solidworks, "installed_versions", lambda: [2024, 2026])
    monkeypatch.setattr(
        restore.solidworks,
        "find_installation",
        lambda year=None: solidworks.Installation(2024, sw2024_dir) if year == 2024 else None,
    )
    monkeypatch.setattr(restore.environment, "detect_sw_data", lambda year: None)

    backup = make_backup(tmp_path, year=2026)
    backup.tree["keys"]["SOLIDWORKS 2026"]["values"]["InstallTool"] = {
        "type": "REG_SZ",
        "data": r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\korean",
    }

    plan = restore.plan_restore(backup, make_env(year=2026), target_version=2024)
    assert plan.target_version == 2024
    assert plan.version_map == {2026: 2024}
    assert all("SOLIDWORKS 2024" in op.key for op in plan.ops)
    values = {op.name: op.new for op in plan.ops}
    assert values["InstallTool"] == str(sw2024_dir / "lang" / "korean")


def test_version_gap_issue_blocks_large_gaps() -> None:
    assert restore.version_gap_issue(2026, 2026) is None
    assert restore.version_gap_issue(2026, 2025) is None
    assert restore.version_gap_issue(2025, 2026) is None
    issue = restore.version_gap_issue(2026, 2024)
    assert issue is not None
    assert "2026" in issue and "2024" in issue


def test_needs_first_run_and_initialize_first_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from Solidworks import solidworks

    sw_dir = tmp_path / "SOLIDWORKS"
    sw_dir.mkdir()
    exe = sw_dir / solidworks.EXE_NAME
    exe.write_bytes(b"")

    state = {"initialized": False, "running": False, "stopped": False}

    monkeypatch.setattr(
        solidworks, "find_installation", lambda year=None: solidworks.Installation(2026, sw_dir)
    )
    monkeypatch.setattr(
        solidworks.registry, "key_exists", lambda path, hive=None: state["initialized"]
    )
    monkeypatch.setattr(
        solidworks.registry,
        "read_subkeys",
        lambda path, hive=None: ["General"] if state["initialized"] else [],
    )
    monkeypatch.setattr(solidworks, "is_running", lambda: state["running"])

    assert solidworks.needs_first_run(2026) is True

    class FakeProc:
        pid = 4242

        def __init__(self, args, **kwargs) -> None:
            state["running"] = True
            state["initialized"] = True

        def poll(self):
            return None if state["running"] else 0

        def wait(self, timeout=None):
            state["running"] = False
            return 0

    def fake_stop(proc, close_timeout=15.0) -> None:
        state["stopped"] = True
        state["running"] = False

    monkeypatch.setattr(solidworks.subprocess, "Popen", FakeProc)
    monkeypatch.setattr(solidworks, "_stop_process", fake_stop)

    ok, msg = solidworks.initialize_first_run(
        2026, timeout=5.0, poll_interval=0.01, settle_seconds=0
    )
    assert ok is True
    assert state["stopped"] is True
    assert "2026" in msg
    assert solidworks.needs_first_run(2026) is False


def test_collect_advisories_detects_language_dummy_and_onedrive(tmp_path: Path) -> None:
    sw_install = tmp_path / "SOLIDWORKS"
    (sw_install / "lang" / "english").mkdir(parents=True)

    user_home = tmp_path / "Users" / "bob"
    (user_home / "Documents").mkdir(parents=True)  # empty local Documents
    onedrive_docs = user_home / "OneDrive" / "Documents"
    onedrive_docs.mkdir(parents=True)

    target = Environment(
        hostname="NEWPC",
        user="bob",
        user_home=user_home,
        repo_root=tmp_path / "repo",
        programdata=tmp_path / "ProgramData" / "SolidWorks",
        sw_version=2026,
        sw_install=sw_install,
        platform="Windows",
        python="3.12",
    )
    plan = restore.Plan(
        ops=[
            restore.Op(
                r"Software\SolidWorks\SOLIDWORKS 2026\DesignCheck\CommonSettings",
                "CurrentLanguage",
                "REG_SZ",
                "korean",
                None,
                "create",
            ),
            restore.Op(
                r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences",
                "Dimension Favorite Folders",
                "REG_SZ",
                str(user_home / "Documents"),
                None,
                "create",
            ),
        ],
        unresolved=[
            restore.Unresolved(
                r"Software\SolidWorks\SOLIDWORKS 2026\Routing",
                "Import Electrical Excel names",
                r"c:\import.xls",
            )
        ],
    )

    advisories = restore.collect_advisories(plan, target)
    kinds = [item.kind for item in advisories]
    assert kinds == ["language", "dummy_path", "onedrive_documents"]
    rendered = restore.format_advisories(advisories)
    assert "korean" in rendered
    assert r"c:\import.xls" in rendered
    assert str(onedrive_docs) in rendered


def test_verify_paths_and_plan_missing_filter_benign_solidworks_defaults(tmp_path: Path) -> None:
    pd_2026 = tmp_path / "ProgramData" / "SolidWorks" / "SOLIDWORKS 2026"
    pd_2026.mkdir(parents=True)
    missing_real = tmp_path / "actually_missing_templates"

    cam_img = (
        "C:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS CAM\\lang\\Korean\\Setup_Sheet_Images\\"
    )
    cam_tpl = (
        "C:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS CAM\\lang\\Korean\\Setup_Sheet_Templates\\"
    )

    plan = restore.Plan(
        ops=[
            # Lazy-created user dictionary whose parent exists -> benign
            restore.Op(
                r"Software\SolidWorks\SOLIDWORKS 2026\Spelling Settings",
                "User Dictionary1",
                "REG_SZ",
                str(pd_2026 / "swdictionary.dic"),
                None,
                "create",
            ),
            # User dictionary whose parent does NOT exist -> still reported
            restore.Op(
                r"Software\SolidWorks\SOLIDWORKS 2026\Spelling Settings",
                "User Dictionary1",
                "REG_SZ",
                str(tmp_path / "nonexistent_parent" / "swdictionary.dic"),
                None,
                "create",
            ),
            # SOLIDWORKS CAM default Program Files Setup Sheet paths -> benign
            restore.Op(
                r"Software\SolidWorks\SOLIDWORKS CAM\2026",
                "SSImgPath",
                "REG_SZ",
                cam_img,
                None,
                "create",
            ),
            restore.Op(
                r"Software\SolidWorks\SOLIDWORKS CAM\2026",
                "SSTemplatePath",
                "REG_SZ",
                cam_tpl,
                None,
                "create",
            ),
            # Built-in dummy Excel path -> benign in verify_paths
            restore.Op(
                r"Software\SolidWorks\SOLIDWORKS 2026\Routing",
                "Import Electrical Excel names",
                "REG_SZ",
                r"c:\import.xls",
                None,
                "create",
            ),
            # Genuine missing folder -> must still be reported
            restore.Op(
                r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences",
                "Document Template Folders",
                "REG_SZ",
                str(missing_real),
                None,
                "create",
            ),
        ]
    )

    issues = restore.verify_paths(plan)
    assert [(item.name, item.path) for item in issues] == [
        ("User Dictionary1", str(tmp_path / "nonexistent_parent" / "swdictionary.dic")),
        ("Document Template Folders", str(missing_real)),
    ]

    # plan_restore also suppresses benign CAM Setup Sheet paths from plan.missing
    backup = make_backup(tmp_path, year=2026)
    backup.tree["keys"]["SOLIDWORKS CAM"] = {
        "path": r"Software\SolidWorks\SOLIDWORKS CAM",
        "values": {},
        "keys": {
            "2026": {
                "path": r"Software\SolidWorks\SOLIDWORKS CAM\2026",
                "values": {
                    "SSImgPath": {"type": "REG_SZ", "data": cam_img},
                    "SSTemplatePath": {"type": "REG_SZ", "data": cam_tpl},
                },
                "keys": {},
            }
        },
    }
    restored_plan = restore.plan_restore(backup, make_env(year=2026))
    assert not any(item.name in ("SSImgPath", "SSTemplatePath") for item in restored_plan.missing)
