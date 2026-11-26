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
