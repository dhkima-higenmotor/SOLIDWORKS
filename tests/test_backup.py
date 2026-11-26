"""Backup creation / listing tests (registry dump is replaced)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from Solidworks import backup, registry
from Solidworks.environment import Environment

TREE = {
    "path": r"Software\SolidWorks",
    "values": {},
    "keys": {
        "SOLIDWORKS 2026": {
            "path": r"Software\SolidWorks\SOLIDWORKS 2026",
            "values": {"AutoSave": {"type": "REG_SZ", "data": "1"}},
            "keys": {
                "Recent File List": {
                    "path": r"Software\SolidWorks\SOLIDWORKS 2026\Recent File List",
                    "values": {"File1": {"type": "REG_SZ", "data": r"C:\a\b.sldprt"}},
                    "keys": {},
                },
                "ExtReferences": {
                    "path": r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences",
                    "values": {
                        "Content Manager Folders": {
                            "type": "REG_SZ",
                            "data": r"D:\github\SOLIDWORKS\LIB",
                        }
                    },
                    "keys": {},
                },
            },
        }
    },
}


def make_env(repo: Path) -> Environment:
    return Environment(
        hostname="TESTPC",
        user="tester",
        user_home=Path(r"C:\Users\tester"),
        repo_root=repo,
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
    )


@pytest.fixture(autouse=True)
def fake_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backup.registry, "dump_tree", lambda path, hive=None: TREE)


def test_create_writes_manifest_and_registry(tmp_path: Path) -> None:
    created = backup.create(tmp_path / "backups", make_env(tmp_path), label="test")

    assert created.path.is_dir()
    assert (created.path / backup.MANIFEST_NAME).is_file()
    assert (created.path / backup.REGISTRY_NAME).is_file()
    assert created.label == "test"
    assert created.sw_version == 2026
    assert created.value_count == 2  # AutoSave + Content Manager Folders (volatile excluded)


def test_create_excludes_volatile_by_default(tmp_path: Path) -> None:
    created = backup.create(tmp_path / "backups", make_env(tmp_path))
    data = json.loads((created.path / backup.REGISTRY_NAME).read_text(encoding="utf-8"))
    year = data["keys"]["SOLIDWORKS 2026"]
    assert "Recent File List" not in year["keys"]
    assert "ExtReferences" in year["keys"]
    assert "Recent File List" in created.manifest["excluded_keys"]


def test_create_can_include_volatile(tmp_path: Path) -> None:
    created = backup.create(tmp_path / "backups", make_env(tmp_path), include_volatile=True)
    data = json.loads((created.path / backup.REGISTRY_NAME).read_text(encoding="utf-8"))
    assert "Recent File List" in data["keys"]["SOLIDWORKS 2026"]["keys"]


def test_manifest_records_option_coverage(tmp_path: Path) -> None:
    created = backup.create(tmp_path / "backups", make_env(tmp_path))
    stats = created.option_stats
    assert stats["version"] == 2026
    # "(root)" (AutoSave) and ExtReferences; Recent File List is pruned
    assert stats["groups"] == 2
    assert stats["values"] == 2


def test_create_avoids_directory_collision(tmp_path: Path) -> None:
    root = tmp_path / "backups"
    first = backup.create(root, make_env(tmp_path))
    second = backup.create(root, make_env(tmp_path))
    assert first.path != second.path


def test_list_backups_returns_newest_first(tmp_path: Path) -> None:
    root = tmp_path / "backups"
    first = backup.create(root, make_env(tmp_path))
    second = backup.create(root, make_env(tmp_path))
    listed = backup.list_backups(root)
    assert [item.path.name for item in listed] == [second.path.name, first.path.name]


def test_list_backups_ignores_other_directories(tmp_path: Path) -> None:
    root = tmp_path / "backups"
    (root / "not-a-backup").mkdir(parents=True)
    assert backup.list_backups(root) == []


def test_load_rejects_non_backup(tmp_path: Path) -> None:
    with pytest.raises(backup.BackupError):
        backup.Backup.load(tmp_path)


def test_prune_removes_nested_keys() -> None:
    pruned = backup.prune(TREE, frozenset({"ExtReferences"}))
    year = pruned["keys"]["SOLIDWORKS 2026"]
    assert "ExtReferences" not in year["keys"]
    assert "Recent File List" in year["keys"]
    # The original tree is untouched
    assert "ExtReferences" in TREE["keys"]["SOLIDWORKS 2026"]["keys"]


def test_iter_tree_flattens_paths() -> None:
    paths = [path for path, _values in registry.iter_tree(TREE)]
    assert r"Software\SolidWorks" in paths
    assert r"Software\SolidWorks\SOLIDWORKS 2026\ExtReferences" in paths


def test_team_standard_missing_returns_none(tmp_path: Path) -> None:
    assert backup.team_standard(tmp_path) is None


def test_promote_standard_copies_and_replaces(tmp_path: Path) -> None:
    root = tmp_path / "backups"
    first = backup.create(root, make_env(tmp_path), label="first")
    promoted = backup.promote_standard(first, tmp_path)
    assert promoted.path.name == backup.STANDARD_DIR
    assert promoted.label == "first"
    assert promoted.value_count == first.value_count

    second = backup.create(root, make_env(tmp_path), label="second")
    backup.promote_standard(second, tmp_path)
    assert backup.team_standard(tmp_path).label == "second"


def test_list_backups_puts_team_standard_first(tmp_path: Path) -> None:
    root = tmp_path / "backups"
    first = backup.create(root, make_env(tmp_path), label="first")
    second = backup.create(root, make_env(tmp_path), label="second")
    backup.promote_standard(first, tmp_path)

    listed = backup.list_backups(root)
    assert backup.is_team_standard(listed[0])
    others = {item.path.name for item in listed if not backup.is_team_standard(item)}
    assert others == {first.path.name, second.path.name}


def test_delete_refuses_team_standard(tmp_path: Path) -> None:
    root = tmp_path / "backups"
    created = backup.create(root, make_env(tmp_path))
    promoted = backup.promote_standard(created, tmp_path)
    with pytest.raises(backup.BackupError):
        backup.delete(promoted)
    assert promoted.path.exists()


def test_created_backups_never_use_the_standard_name(tmp_path: Path) -> None:
    root = tmp_path / "backups"
    created = backup.create(root, make_env(tmp_path))
    assert created.path.name != backup.STANDARD_DIR


def test_stats_values_counts_full_tree_not_just_last_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree_with_extra = {
        "path": r"Software\SolidWorks",
        "values": {},
        "keys": {
            **TREE["keys"],
            "AllowList": {
                "path": r"Software\SolidWorks\AllowList",
                "values": {
                    "GPU1": {"type": "REG_SZ", "data": "ok"},
                    "GPU2": {"type": "REG_SZ", "data": "ok"},
                },
                "keys": {},
            },
        },
    }
    monkeypatch.setattr(backup.registry, "dump_tree", lambda path, hive=None: tree_with_extra)
    created = backup.create(tmp_path / "backups", make_env(tmp_path))
    # 2 option values + 2 AllowList values = 4 total (not overwritten by by_version loop)
    assert created.value_count == 4
    assert created.option_stats["values"] == 2
    assert created.option_stats["by_version"]["2026"]["values"] == 2
    assert not hasattr(backup, "STANDARD_NAME")


def test_manifest_preserves_sw_data(tmp_path: Path) -> None:
    env = Environment(
        hostname="TESTPC",
        user="tester",
        user_home=Path(r"C:\Users\tester"),
        repo_root=tmp_path,
        programdata=Path(r"C:\ProgramData\SolidWorks"),
        sw_version=2026,
        sw_install=Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"),
        platform="Windows",
        python="3.12",
        sw_data=Path(r"C:\SOLIDWORKS Data"),
    )
    created = backup.create(tmp_path / "backups", env)
    assert created.environment.sw_data == Path(r"C:\SOLIDWORKS Data")
