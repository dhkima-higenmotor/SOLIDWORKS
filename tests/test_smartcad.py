"""SmartCAD backup / restore tests (the real registry is never written)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from Solidworks import registry, smartcad

REGISTRY_KEY = r"Software\SOFTLOID\SmartCAD 2026 Professional x64"

TREE = {
    "path": REGISTRY_KEY,
    "values": {"UILANG": {"type": "REG_SZ", "data": "KOR"}},
    "keys": {
        "Profiles": {
            "path": REGISTRY_KEY + r"\Profiles",
            "values": {"Count": {"type": "REG_DWORD", "data": 2}},
            "keys": {},
        }
    },
}


def make_product(tmp_path: Path, name: str = "SmartCAD 2026 Professional x64") -> smartcad.Product:
    data = tmp_path / "appdata" / name
    (data / "Profiles").mkdir(parents=True)
    (data / "Profiles" / "dhkma.xml").write_text("<Profile/>", encoding="utf-8")
    (data / "dhkma.CUI").write_bytes(b"cui")
    (data / "Spelling").mkdir()
    (data / "Spelling" / "ko_KR.dic").write_bytes(b"dictionary")
    (data / "Backup" / "Daily").mkdir(parents=True)
    (data / "Backup" / "Daily" / "old.CUI").write_bytes(b"internal backup")
    version, edition = smartcad.parse_product_name(name)
    return smartcad.Product(
        name=name,
        version=version,
        edition=edition,
        data_dir=data,
        registry_key=registry.join_path(smartcad.REGISTRY_ROOT, name),
    )


def test_parse_product_name() -> None:
    assert smartcad.parse_product_name("SmartCAD 2026 Professional x64") == (
        2026,
        "Professional x64",
    )
    assert smartcad.parse_product_name("SmartCAD") == (None, "")
    assert smartcad.compact_product_name(2026, "Professional x64") == "SmartCAD2026x64"
    assert smartcad.compact_product_name(None, "") == "SmartCAD"


def test_target_product_prefers_the_backed_up_version(tmp_path: Path) -> None:
    def installed(name: str, version: int) -> smartcad.Product:
        folder = tmp_path / f"install-{version}"
        folder.mkdir()
        (folder / "SmartCAD.exe").write_bytes(b"")
        return smartcad.Product(
            name=name,
            version=version,
            edition="Professional x64",
            data_dir=tmp_path / name,
            registry_key=registry.join_path(smartcad.REGISTRY_ROOT, name),
            install_dir=folder,
        )

    product_2025 = installed("SmartCAD 2025 Professional x64", 2025)
    product_2026 = installed("SmartCAD 2026 Professional x64", 2026)
    backup = smartcad.Backup(
        tmp_path / "backup",
        {
            "product": product_2025.name,
            "version": 2025,
            "edition": "Professional x64",
        },
    )

    selected = smartcad._select_target_product([product_2025, product_2026], backup)
    assert selected is not None
    assert selected.version == 2025


def test_create_writes_manifest_files_and_registry(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"

    created = smartcad.create(root, label="probe", product=product, registry_tree=TREE)

    assert created.path.is_dir()
    assert (created.path / smartcad.MANIFEST_NAME).is_file()
    assert (created.path / smartcad.REGISTRY_NAME).is_file()
    assert created.label == "probe"
    assert created.product == product.name
    assert created.version == 2026
    assert created.file_count == 3
    assert created.value_count == 2
    assert created.byte_count > 0
    assert not (created.path / smartcad.FILES_DIR / "Backup").exists()
    assert (created.path / smartcad.FILES_DIR / "dhkma.CUI").is_file()
    assert created.manifest["environment"]["user_home"]
    assert created.manifest["products"]
    assert created.manifest["install"]["registry_key"].endswith(product.name)


def test_create_never_uses_the_standard_name(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"
    created = smartcad.create(root, product=product, registry_tree=TREE)
    assert created.path.name != smartcad.STANDARD_DIR
    assert created.is_team_standard is False


def test_list_backups_puts_the_team_standard_first(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"
    first = smartcad.create(root, label="first", product=product, registry_tree=TREE)
    second = smartcad.create(root, label="second", product=product, registry_tree=TREE)
    shutil.copytree(first.path, root / smartcad.STANDARD_DIR)

    listed = smartcad.list_backups(root)
    assert listed[0].is_team_standard
    assert smartcad.team_standard(root).label == "first"
    assert {item.path.name for item in listed[1:]} == {first.path.name, second.path.name}


def test_delete_refuses_the_team_standard(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    root = tmp_path / "SmartCAD" / "backups"
    created = smartcad.create(root, product=product, registry_tree=TREE)
    shutil.copytree(created.path, root / smartcad.STANDARD_DIR)
    standard = smartcad.team_standard(root)
    assert standard is not None

    with pytest.raises(smartcad.SmartCadError):
        smartcad.delete(standard)
    assert standard.path.exists()


def test_load_rejects_a_plain_folder(tmp_path: Path) -> None:
    with pytest.raises(smartcad.SmartCadError):
        smartcad.Backup.load(tmp_path)


def test_plan_restore_maps_to_the_current_product(tmp_path: Path) -> None:
    source_product = make_product(tmp_path, "SmartCAD 2025 Standard x64")
    root = tmp_path / "SmartCAD" / "backups"
    created = smartcad.create(root, label="portable", product=source_product, registry_tree=TREE)

    target_product = smartcad.Product(
        name="SmartCAD 2026 Professional x64",
        version=2026,
        edition="Professional x64",
        data_dir=tmp_path / "target" / "SmartCAD 2026 Professional x64",
        registry_key=REGISTRY_KEY,
    )
    plan = smartcad.plan_restore(
        created, target_product, repo_root=tmp_path, require_installed=False
    )

    assert plan.product is target_product
    assert plan.source_registry_key == source_product.registry_key
    assert plan.value_count == 2
    assert plan.files
    assert plan.rules
    assert all(target.is_relative_to(target_product.data_dir) for _source, target in plan.files)
    assert not plan.empty

    report = smartcad.execute(
        plan, registry_enabled=False, check_running=False, require_installed=False
    )
    assert report.ok
    assert report.files == len(plan.files)
    assert (target_product.data_dir / "dhkma.CUI").read_bytes() == b"cui"


def test_plan_restore_requires_an_installation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = make_product(tmp_path)
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups", product=product, registry_tree=TREE
    )
    monkeypatch.setattr(smartcad, "is_installed", lambda: False)

    with pytest.raises(smartcad.SmartCadNotInstalledError):
        smartcad.plan_restore(created)


def test_remap_text_maps_known_roots_and_keeps_boundaries() -> None:
    rules = [
        smartcad.PathRule(Path(r"C:\Users\old"), Path(r"C:\Users\new")),
        smartcad.PathRule(Path(r"D:\github\SOLIDWORKS"), Path(r"C:\work\SOLIDWORKS")),
    ]
    text = (
        r"C:\Users\old\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64"
        r";D:\github\SOLIDWORKS\templates"
        r";C:\Users\oldman\Documents"
    )
    result = smartcad.remap_text(text, rules)

    assert r"C:\Users\new\AppData\Roaming" in result
    assert r"C:\work\SOLIDWORKS\templates" in result
    assert r"C:\Users\oldman\Documents" in result


def test_build_remap_rules_covers_user_programdata_install_and_repo() -> None:
    source = {
        "user_home": r"C:\Users\old",
        "appdata": r"C:\Users\old\AppData\Roaming",
        "localappdata": r"C:\Users\old\AppData\Local",
        "programdata": r"C:\ProgramData",
        "repo_root": r"D:\github\SOLIDWORKS",
        "user": "old",
        "install_dir": r"C:\Program Files\SOFTLOID\SmartCAD 2026 Professional x64",
        "roaming_dir": r"C:\Users\old\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64",
        "local_dir": r"C:\Users\old\AppData\Local\SOFTLOID\SmartCAD2026x64",
        "programdata_dir": r"C:\ProgramData\SOFTLOID\old\SmartCAD2026x64",
    }
    target_product = smartcad.Product(
        name="SmartCAD 2027 Professional x64",
        version=2027,
        edition="Professional x64",
        data_dir=Path(r"C:\Users\new\AppData\Roaming\SOFTLOID\SmartCAD 2027 Professional x64"),
        registry_key=r"Software\SOFTLOID\SmartCAD 2027 Professional x64",
        local_dir=Path(r"C:\Users\new\AppData\Local\SOFTLOID\SmartCAD2027x64"),
        programdata_dir=Path(r"C:\ProgramData\SOFTLOID\new\SmartCAD2027x64"),
        install_dir=Path(r"C:\Program Files\SOFTLOID\SmartCAD 2027 Professional x64"),
    )
    target = {
        "user_home": r"C:\Users\new",
        "appdata": r"C:\Users\new\AppData\Roaming",
        "localappdata": r"C:\Users\new\AppData\Local",
        "programdata": r"C:\ProgramData",
        "repo_root": r"C:\work\SOLIDWORKS",
        "user": "new",
        "install_dir": str(target_product.install_dir),
        "roaming_dir": str(target_product.data_dir),
        "local_dir": str(target_product.local_dir),
        "programdata_dir": str(target_product.programdata_dir),
    }
    rules = smartcad.build_remap_rules(
        source,
        target,
        [
            {
                "name": "SmartCAD 2026 Professional x64",
                "version": 2026,
                "edition": "Professional x64",
            }
        ],
        target_product,
    )

    text = (
        r"C:\Users\old\Documents\drawing.dwg"
        r";C:\Users\old\Documents\SmartCAD2026x64\AutoSaveDrawing"
        r";C:\ProgramData\SOFTLOID\old\SmartCAD2026x64\Print Styles"
        r";C:\Program Files\SOFTLOID\SmartCAD 2026 Professional x64\Fonts"
        r";D:\github\SOLIDWORKS\Fonts_TrueType"
    )
    result = smartcad.remap_text(text, rules)

    assert r"C:\Users\new\Documents\drawing.dwg" in result
    assert r"C:\Users\new\Documents\SmartCAD2027x64\AutoSaveDrawing" in result
    assert r"C:\ProgramData\SOFTLOID\new\SmartCAD2027x64\Print Styles" in result
    assert r"C:\Program Files\SOFTLOID\SmartCAD 2027 Professional x64\Fonts" in result
    assert r"C:\work\SOLIDWORKS\Fonts_TrueType" in result


def test_remap_text_rewrites_xml_files(tmp_path: Path) -> None:
    path = tmp_path / "profile.xml"
    path.write_text(
        r"<Path>C:\Users\old\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64</Path>",
        encoding="utf-8",
    )
    rules = [
        smartcad.PathRule(
            Path(r"C:\Users\old\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64"),
            Path(r"C:\Users\new\AppData\Roaming\SOFTLOID\SmartCAD 2027 Professional x64"),
        )
    ]
    changed = smartcad._rewrite_text_file(path, smartcad.Remapper(rules))
    content = path.read_text(encoding="utf-8")
    assert changed is True
    assert r"C:\Users\new\AppData\Roaming\SOFTLOID\SmartCAD 2027 Professional x64" in content


def test_remap_registry_path_renames_the_product_key() -> None:
    source = r"Software\SOFTLOID\SmartCAD 2025 Standard x64"
    target = r"Software\SOFTLOID\SmartCAD 2026 Professional x64"
    assert smartcad.remap_registry_path(source, source, target) == target
    assert (
        smartcad.remap_registry_path(source + r"\Profiles\dhkma", source, target)
        == target + r"\Profiles\dhkma"
    )
    assert smartcad.remap_registry_path(r"Software\Other", source, target) == r"Software\Other"


def test_execute_refuses_while_smartcad_is_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = make_product(tmp_path)
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=product,
        registry_tree=TREE,
    )
    plan = smartcad.plan_restore(created, product, require_installed=False)
    monkeypatch.setattr(smartcad, "is_running", lambda: True)

    with pytest.raises(smartcad.SmartCadError):
        smartcad.execute(plan, registry_enabled=False, require_installed=False)


def test_plan_restore_skips_volatile_entries_by_default(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    rich_tree = {
        "path": REGISTRY_KEY,
        "values": {
            "installed": {"type": "REG_DWORD", "data": 1},
            "ShortcutsOnDesktop": {"type": "REG_DWORD", "data": 1},
        },
        "keys": {
            "Setup": {
                "path": REGISTRY_KEY + r"\Setup",
                "values": {"SerialNumber": {"type": "REG_SZ", "data": "ABC-123"}},
                "keys": {},
            },
            "Recent File List": {
                "path": REGISTRY_KEY + r"\Recent File List",
                "values": {"File1": {"type": "REG_SZ", "data": r"D:\secret\a.dwg"}},
                "keys": {},
            },
            "Settings": {
                "path": REGISTRY_KEY + r"\Settings",
                "values": {"UILANG": {"type": "REG_SZ", "data": "KOR"}},
                "keys": {
                    "Dialogs": {
                        "path": REGISTRY_KEY + r"\Settings\Dialogs",
                        "values": {},
                        "keys": {
                            "Dlg32579": {
                                "path": REGISTRY_KEY + r"\Settings\Dialogs\Dlg32579",
                                "values": {"": {"type": "REG_BINARY", "data": "AAAA"}},
                                "keys": {},
                            }
                        },
                    }
                },
            },
            "Profiles": {
                "path": REGISTRY_KEY + r"\Profiles",
                "values": {"": {"type": "REG_SZ", "data": "dhkma"}},
                "keys": {
                    "dhkma": {
                        "path": REGISTRY_KEY + r"\Profiles\dhkma",
                        "values": {},
                        "keys": {
                            "CuiBackup": {
                                "path": REGISTRY_KEY + r"\Profiles\dhkma\CuiBackup",
                                "values": {"Daily": {"type": "REG_QWORD", "data": 12345}},
                                "keys": {},
                            },
                            "Config": {
                                "path": REGISTRY_KEY + r"\Profiles\dhkma\Config",
                                "values": {
                                    "_LASTUSEDPATH": {
                                        "type": "REG_SZ",
                                        "data": r"C:\Users\old\Downloads",
                                    },
                                    "FONTPATH": {
                                        "type": "REG_SZ",
                                        "data": r"D:\github\SOLIDWORKS\Fonts_AutoCAD",
                                    },
                                },
                                "keys": {
                                    "plot": {
                                        "path": REGISTRY_KEY + r"\Profiles\dhkma\Config\plot",
                                        "values": {
                                            "PrinterName": {
                                                "type": "REG_SZ",
                                                "data": "Microsoft Print to PDF",
                                            },
                                            "PrinterSettingsPublic": {
                                                "type": "REG_BINARY",
                                                "data": "AAAA",
                                            },
                                            "PrinterSettingsPrivate": {
                                                "type": "REG_BINARY",
                                                "data": "BBBB",
                                            },
                                        },
                                        "keys": {},
                                    }
                                },
                            },
                        },
                    }
                },
            },
        },
    }
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=product,
        registry_tree=rich_tree,
        repo_root=tmp_path,
    )

    plan = smartcad.plan_restore(
        created,
        product,
        repo_root=tmp_path,
        require_installed=False,
        profile_name="dhkma",
    )
    flat = {
        (path, name) for path, entries in registry.iter_tree(plan.registry_tree) for name in entries
    }
    assert plan.skipped_volatile == 8
    assert (REGISTRY_KEY, "ShortcutsOnDesktop") in flat
    assert (REGISTRY_KEY + r"\Settings", "UILANG") in flat
    assert (REGISTRY_KEY + r"\Profiles\dhkma\Config", "FONTPATH") in flat
    assert (REGISTRY_KEY + r"\Profiles\dhkma\Config\plot", "PrinterName") in flat
    assert (REGISTRY_KEY, "installed") not in flat
    assert all("Recent File List" not in p for p, _ in flat)
    assert all("Setup" not in p for p, _ in flat)
    assert all("Dialogs" not in p for p, _ in flat)
    assert all("CuiBackup" not in p for p, _ in flat)
    volatile_names = ("PrinterSettingsPublic", "PrinterSettingsPrivate", "_LASTUSEDPATH")
    assert all(n not in volatile_names for _, n in flat)

    full_plan = smartcad.plan_restore(
        created,
        product,
        repo_root=tmp_path,
        require_installed=False,
        include_volatile=True,
    )
    assert full_plan.skipped_volatile == 0
    assert full_plan.value_count == plan.value_count + 8


def test_git_lfs_pointer_is_detected_and_not_copied(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    (product.data_dir / "Templates").mkdir()
    pointer = (
        b"version https://git-lfs.github.com/spec/v1\noid sha256:0123456789abcdef\nsize 14207\n"
    )
    (product.data_dir / "Templates" / "icad.dwg").write_bytes(pointer)
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=product,
        registry_tree=TREE,
        repo_root=tmp_path,
    )

    target_dir = tmp_path / "target" / "SmartCAD 2026 Professional x64"
    (target_dir / "Templates").mkdir(parents=True)
    (target_dir / "Templates" / "icad.dwg").write_bytes(b"REAL_DWG_DATA")
    target = smartcad.Product(
        name=product.name,
        version=2026,
        edition="Professional x64",
        data_dir=target_dir,
        registry_key=REGISTRY_KEY,
    )
    plan = smartcad.plan_restore(created, target, repo_root=tmp_path, require_installed=False)
    assert len(plan.lfs_pointers) == 1
    assert any("Git LFS" in warning for warning in plan.warnings)

    report = smartcad.execute(
        plan, registry_enabled=False, check_running=False, require_installed=False
    )
    assert not report.ok
    assert any("Git LFS pointer" in item for item in report.failures)
    # Existing real template must remain untouched.
    assert (target_dir / "Templates" / "icad.dwg").read_bytes() == b"REAL_DWG_DATA"


def test_remap_text_respects_unicode_and_space_boundaries() -> None:
    rules = [smartcad.PathRule(Path(r"C:\Users\dhkima"), Path(r"C:\Users\alice"))]
    text = (
        r"C:\Users\dhkima\Documents"
        r";C:\Users\dhkima가\Documents"
        r";C:\Users\dhkima (old)\Documents"
        r";C:\Users\dhkima"
    )
    result = smartcad.remap_text(text, rules)
    parts = result.split(";")
    assert parts[0] == r"C:\Users\alice\Documents"
    assert parts[1] == r"C:\Users\dhkima가\Documents"
    assert parts[2] == r"C:\Users\dhkima (old)\Documents"
    assert parts[3] == r"C:\Users\alice"


def test_build_remap_rules_handles_onedrive_documents_redirection() -> None:
    source = {
        "user_home": r"C:\Users\old",
        "documents": r"C:\Users\old\Documents",
        "appdata": r"C:\Users\old\AppData\Roaming",
        "localappdata": r"C:\Users\old\AppData\Local",
        "programdata": r"C:\ProgramData",
        "repo_root": r"D:\github\SOLIDWORKS",
        "user": "old",
    }
    target_product = smartcad.Product(
        name="SmartCAD 2026 Professional x64",
        version=2026,
        edition="Professional x64",
        data_dir=Path(r"C:\Users\new\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64"),
        registry_key=REGISTRY_KEY,
    )
    target = {
        "user_home": r"C:\Users\new",
        "documents": r"C:\Users\new\OneDrive - HigenRnM\Documents",
        "appdata": r"C:\Users\new\AppData\Roaming",
        "localappdata": r"C:\Users\new\AppData\Local",
        "programdata": r"C:\ProgramData",
        "repo_root": r"C:\work\SOLIDWORKS",
        "user": "new",
    }
    rules = smartcad.build_remap_rules(source, target, [], target_product)
    result = smartcad.remap_text(
        "C:\\Users\\old\\Documents\\;C:\\Users\\old\\AppData\\Local\\Temp\\", rules
    )
    assert "C:\\Users\\new\\OneDrive - HigenRnM\\Documents\\" in result
    assert "C:\\Users\\new\\AppData\\Local\\Temp\\" in result


def test_remap_registry_data_prunes_missing_bare_drive_from_srchpath() -> None:
    remapper = smartcad.Remapper(
        [smartcad.PathRule(Path(r"D:\github\SOLIDWORKS"), Path(r"C:\work\SOLIDWORKS"))]
    )
    entry = {"type": "REG_SZ", "data": "D:\\github\\SOLIDWORKS\\templates\\;Q:\\;C:\\Windows\\"}
    remapped = smartcad.remap_registry_data(entry, remapper, value_name="SRCHPATH")
    assert "C:\\work\\SOLIDWORKS\\templates\\" in str(remapped)
    assert "Q:\\" not in str(remapped)
    assert "C:\\Windows\\" in str(remapped)


def test_plan_restore_warns_on_version_edition_language_and_first_run(tmp_path: Path) -> None:
    source_product = make_product(tmp_path, "SmartCAD 2026 Professional x64")
    tree = {
        "path": source_product.registry_key,
        "values": {},
        "keys": {
            "Settings": {
                "path": source_product.registry_key + r"\Settings",
                "values": {"UILANG": {"type": "REG_SZ", "data": "KOR"}},
                "keys": {},
            }
        },
    }
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=source_product,
        registry_tree=tree,
        repo_root=tmp_path,
    )

    install_dir = tmp_path / "install"
    (install_dir / "Lang" / "ENG").mkdir(parents=True)
    (install_dir / "SmartCAD.exe").write_bytes(b"")
    target = smartcad.Product(
        name="SmartCAD 2025 Standard x64",
        version=2025,
        edition="Standard x64",
        data_dir=tmp_path / "missing-roaming",
        registry_key=r"Software\SOFTLOID\SmartCAD 2025 Standard x64",
        programdata_dir=tmp_path / "missing-programdata",
        install_dir=install_dir,
    )

    plan = smartcad.plan_restore(created, target, repo_root=tmp_path, require_installed=False)
    # Run warning check explicitly with require_installed=True via helper too
    warnings_installed = smartcad._collect_plan_warnings(
        created, target, plan.registry_tree, [], require_installed=True
    )
    assert any("first-run" in w for w in warnings_installed)
    assert any("Version mismatch" in w for w in plan.warnings)
    assert any("Edition mismatch" in w for w in plan.warnings)
    assert any("Language pack mismatch" in w for w in plan.warnings)


def test_repo_root_for_handles_backup_subfolder(tmp_path: Path) -> None:
    standard = tmp_path / "SmartCAD" / "backups" / "standard"
    standard.mkdir(parents=True)
    assert smartcad._repo_root_for(standard) == tmp_path.resolve()
    assert smartcad._repo_root_for(standard.parent) == tmp_path.resolve()


def test_rewrite_text_file_handles_cp949(tmp_path: Path) -> None:
    path = tmp_path / "korean.ini"
    path.write_bytes(r"경로=C:\Users\old\Documents\도면".encode("cp949"))
    rules = [smartcad.PathRule(Path(r"C:\Users\old"), Path(r"C:\Users\new"))]
    changed = smartcad._rewrite_text_file(path, smartcad.Remapper(rules))
    assert changed is True
    assert path.read_bytes().decode("cp949") == r"경로=C:\Users\new\Documents\도면"


def test_verify_paths_detects_missing_paths(tmp_path: Path) -> None:
    existing = tmp_path / "exists"
    existing.mkdir()
    missing = tmp_path / "does_not_exist"
    product = make_product(tmp_path)
    tree = {
        "path": REGISTRY_KEY,
        "values": {},
        "keys": {
            "Profiles": {
                "path": REGISTRY_KEY + r"\Profiles",
                "values": {},
                "keys": {
                    "Default": {
                        "path": REGISTRY_KEY + r"\Profiles\Default",
                        "values": {
                            "FONTPATH": {"type": "REG_SZ", "data": f"{existing};{missing}"},
                        },
                        "keys": {},
                    }
                },
            }
        },
    }
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=product,
        registry_tree=tree,
        repo_root=tmp_path,
    )
    plan = smartcad.plan_restore(created, product, repo_root=tmp_path, require_installed=False)
    issues = smartcad.verify_paths(plan)
    assert len(issues) == 1
    assert issues[0].name == "FONTPATH"
    assert issues[0].path == str(missing)


def test_read_install_registry_prefers_curver(monkeypatch: pytest.MonkeyPatch) -> None:
    values_by_key = {
        r"SOFTWARE\SOFTLOID\SmartCAD 2026 Professional x64": {"CurVer": "14.22"},
        r"SOFTWARE\SOFTLOID\SmartCAD 2026 Professional x64\14.10": {
            "InstallDir": r"C:\Old\SmartCAD\\"
        },
        r"SOFTWARE\SOFTLOID\SmartCAD 2026 Professional x64\14.22": {
            "InstallDir": r"C:\Current\SmartCAD\\"
        },
    }
    monkeypatch.setattr(
        registry,
        "read_values",
        lambda path, hive=None: values_by_key.get(path, {}),
    )
    monkeypatch.setattr(
        registry,
        "read_subkeys",
        lambda path, hive=None: ["14.10", "14.22"],
    )
    merged, install = smartcad._read_install_registry(
        r"SOFTWARE\SOFTLOID\SmartCAD 2026 Professional x64", hive=object()
    )
    assert install == r"C:\Current\SmartCAD\\"
    assert merged["Version"] == "14.22"


def test_plan_restore_renames_active_profile_to_target_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_product = make_product(tmp_path)
    (source_product.data_dir / "Default.CUI").write_bytes(b"default-cui")
    (source_product.data_dir / "default.xml").write_text("<Profile/>", encoding="utf-8")
    (source_product.data_dir / "dhkma.xml").write_text("<Profile/>", encoding="utf-8")
    src_roaming = str(source_product.data_dir)
    profile_tree = {
        "path": REGISTRY_KEY,
        "values": {},
        "keys": {
            "Profiles": {
                "path": REGISTRY_KEY + r"\Profiles",
                "values": {
                    "": {"type": "REG_SZ", "data": "dhkma"},
                    "KOR": {"type": "REG_SZ", "data": "dhkma"},
                },
                "keys": {
                    "Default": {
                        "path": REGISTRY_KEY + r"\Profiles\Default",
                        "values": {},
                        "keys": {
                            "Config": {
                                "path": REGISTRY_KEY + r"\Profiles\Default\Config",
                                "values": {
                                    "CUIPATH": {
                                        "type": "REG_SZ",
                                        "data": f"{src_roaming}\\Default.CUI",
                                    }
                                },
                                "keys": {},
                            }
                        },
                    },
                    "dhkma": {
                        "path": REGISTRY_KEY + r"\Profiles\dhkma",
                        "values": {},
                        "keys": {
                            "Config": {
                                "path": REGISTRY_KEY + r"\Profiles\dhkma\Config",
                                "values": {
                                    "CUIPATH": {
                                        "type": "REG_SZ",
                                        "data": f"{src_roaming}\\dhkma.CUI",
                                    }
                                },
                                "keys": {},
                            }
                        },
                    },
                },
            }
        },
    }
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=source_product,
        registry_tree=profile_tree,
        repo_root=tmp_path,
    )

    target_dir = tmp_path / "target" / "SmartCAD 2026 Professional x64"
    target = smartcad.Product(
        name=source_product.name,
        version=2026,
        edition="Professional x64",
        data_dir=target_dir,
        registry_key=REGISTRY_KEY,
    )
    monkeypatch.setattr(
        smartcad,
        "system_environment",
        lambda repo_root=None: smartcad.Environment(
            hostname="OTHERPC",
            user="alice",
            user_home=tmp_path / "users" / "alice",
            appdata=tmp_path / "users" / "alice" / "AppData" / "Roaming",
            localappdata=tmp_path / "users" / "alice" / "AppData" / "Local",
            programdata=tmp_path / "ProgramData",
            repo_root=tmp_path,
            documents=tmp_path / "users" / "alice" / "Documents",
        ),
    )

    plan = smartcad.plan_restore(created, target, repo_root=tmp_path, require_installed=False)
    assert plan.source_profile == "dhkma"
    assert plan.target_profile == "alice"
    assert plan.profile_renamed is True
    assert "profile dhkma -> alice" in plan.summary()

    # Registry tree renamed from Profiles\dhkma -> Profiles\alice
    flat = {
        (path, name): entry
        for path, entries in registry.iter_tree(plan.registry_tree)
        for name, entry in entries.items()
    }
    assert flat[(REGISTRY_KEY + r"\Profiles", "")]["data"] == "alice"
    assert flat[(REGISTRY_KEY + r"\Profiles", "KOR")]["data"] == "alice"
    assert (REGISTRY_KEY + r"\Profiles\alice\Config", "CUIPATH") in flat
    assert (REGISTRY_KEY + r"\Profiles\dhkma\Config", "CUIPATH") not in flat

    remapper = smartcad.Remapper(plan.rules)
    alice_cui = smartcad.remap_registry_data(
        flat[(REGISTRY_KEY + r"\Profiles\alice\Config", "CUIPATH")],
        remapper,
        value_name="CUIPATH",
    )
    default_cui = smartcad.remap_registry_data(
        flat[(REGISTRY_KEY + r"\Profiles\Default\Config", "CUIPATH")],
        remapper,
        value_name="CUIPATH",
    )
    assert alice_cui == str(target_dir / "alice.CUI")
    assert default_cui == str(target_dir / "Default.CUI")

    report = smartcad.execute(
        plan, registry_enabled=False, check_running=False, require_installed=False
    )
    assert report.ok
    assert (target_dir / "alice.CUI").is_file()
    assert (target_dir / "alice.xml").is_file()
    assert not (target_dir / "dhkma.CUI").exists()
    assert (target_dir / "Default.CUI").is_file()
    assert smartcad.verify_paths(plan) == []


def test_plan_restore_does_not_rename_default_profile(tmp_path: Path) -> None:
    product = make_product(tmp_path)
    default_only_tree = {
        "path": REGISTRY_KEY,
        "values": {},
        "keys": {
            "Profiles": {
                "path": REGISTRY_KEY + r"\Profiles",
                "values": {"": {"type": "REG_SZ", "data": "Default"}},
                "keys": {
                    "Default": {
                        "path": REGISTRY_KEY + r"\Profiles\Default",
                        "values": {},
                        "keys": {},
                    }
                },
            }
        },
    }
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=product,
        registry_tree=default_only_tree,
        repo_root=tmp_path,
    )
    plan = smartcad.plan_restore(
        created, product, repo_root=tmp_path, require_installed=False, profile_name="alice"
    )
    assert plan.source_profile == ""
    assert plan.profile_renamed is False


def test_execute_auto_installs_fonts_and_handles_english_os_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from Solidworks import fonts

    (tmp_path / "Fonts_TrueType").mkdir()
    product = make_product(tmp_path)
    tree = {
        "path": REGISTRY_KEY,
        "values": {},
        "keys": {
            "Profiles": {
                "path": REGISTRY_KEY + r"\Profiles",
                "values": {},
                "keys": {
                    "Default": {
                        "path": REGISTRY_KEY + r"\Profiles\Default",
                        "values": {
                            "CMDBARFONT": {"type": "REG_SZ", "data": "맑은 고딕"},
                            "PlotStampFontName": {"type": "REG_SZ", "data": "맑은 고딕"},
                            "OTHERFONT": {"type": "REG_SZ", "data": "맑은 고딕"},
                        },
                        "keys": {},
                    }
                },
            }
        },
    }
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=product,
        registry_tree=tree,
        repo_root=tmp_path,
    )
    plan = smartcad.plan_restore(created, product, repo_root=tmp_path, require_installed=False)
    assert plan.fonts_dir == tmp_path / "Fonts_TrueType"
    assert "auto Add Fonts" in plan.summary()

    font_calls: list[Path] = []
    written: dict[tuple[str, str], object] = {}

    def fake_install_fonts(fonts_dir: Path, *, destination=None, on_log=None) -> fonts.FontReport:
        font_calls.append(fonts_dir)
        return fonts.FontReport()

    monkeypatch.setattr(smartcad, "install_repository_fonts", fake_install_fonts)
    monkeypatch.setattr(smartcad, "_installed_font_names", lambda: {"noto sans kr"})
    monkeypatch.setattr(
        registry,
        "write_typed_value",
        lambda path, name, kind, data, hive=None: written.__setitem__((path, name), data),
    )

    report = smartcad.execute(
        plan, registry_enabled=True, check_running=False, require_installed=False
    )
    assert report.ok
    assert font_calls == [tmp_path / "Fonts_TrueType"]
    assert report.font_report is not None
    assert "fonts up to date" in report.summary()
    default_key = REGISTRY_KEY + r"\Profiles\Default"
    assert written[(default_key, "CMDBARFONT")] == "Noto Sans KR"
    assert written[(default_key, "PlotStampFontName")] == "Noto Sans KR"
    assert written[(default_key, "OTHERFONT")] == "맑은 고딕"

    # Korean Windows with Malgun Gothic installed keeps '맑은 고딕'.
    assert smartcad.resolve_ui_font_fallback({"malgun gothic", "noto sans kr"}) == ""

    # Opt-out skips auto font install.
    font_calls.clear()
    no_fonts_plan = smartcad.plan_restore(
        created, product, repo_root=tmp_path, require_installed=False, install_fonts=False
    )
    assert no_fonts_plan.fonts_dir is None
    smartcad.execute(
        no_fonts_plan,
        registry_enabled=True,
        check_running=False,
        require_installed=False,
        install_fonts=False,
    )
    assert font_calls == []


def test_plan_and_execute_cleanup_removes_uninstalled_remnants_and_stale_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    roaming = tmp_path / "roaming" / "SOFTLOID"
    local = tmp_path / "local" / "SOFTLOID"
    programdata = tmp_path / "programdata" / "SOFTLOID" / "alice"

    # Active target: 2026 Pro x64
    install_2026 = tmp_path / "install_2026"
    install_2026.mkdir()
    (install_2026 / "SmartCAD.exe").write_bytes(b"")
    target_2026 = smartcad.Product(
        name="SmartCAD 2026 Professional x64",
        version=2026,
        edition="Professional x64",
        data_dir=roaming / "SmartCAD 2026 Professional x64",
        registry_key=r"Software\SOFTLOID\SmartCAD 2026 Professional x64",
        local_dir=local / "SmartCAD2026x64",
        programdata_dir=programdata / "SmartCAD2026x64",
        install_dir=install_2026,
    )
    target_2026.data_dir.mkdir(parents=True)
    target_2026.local_dir.mkdir(parents=True)
    target_2026.programdata_dir.mkdir(parents=True)
    # Stale renamed profile files & stray .bak/.tmp inside target data_dir
    (target_2026.data_dir / "dhkma.CUI").write_bytes(b"old-cui")
    (target_2026.data_dir / "dhkma.xml").write_text("<Old/>", encoding="utf-8")
    (target_2026.data_dir / "Backup" / "Daily").mkdir(parents=True)
    (target_2026.data_dir / "Backup" / "Daily" / "dhkma.CUI").write_bytes(b"old-backup")
    (target_2026.data_dir / "Backup" / "Daily" / "Default.CUI").write_bytes(b"keep-default")
    (target_2026.data_dir / "scratch.tmp").write_bytes(b"tmp")
    (target_2026.data_dir / "Default.CUI.bak").write_bytes(b"bak")

    # Another STILL-INSTALLED version (2025): MUST NOT be cleaned!
    install_2025 = tmp_path / "install_2025"
    install_2025.mkdir()
    (install_2025 / "SmartCAD.exe").write_bytes(b"")
    installed_2025 = smartcad.Product(
        name="SmartCAD 2025 Professional x64",
        version=2025,
        edition="Professional x64",
        data_dir=roaming / "SmartCAD 2025 Professional x64",
        registry_key=r"Software\SOFTLOID\SmartCAD 2025 Professional x64",
        local_dir=local / "SmartCAD2025x64",
        programdata_dir=programdata / "SmartCAD2025x64",
        install_dir=install_2025,
    )
    installed_2025.data_dir.mkdir(parents=True)
    installed_2025.local_dir.mkdir(parents=True)
    installed_2025.programdata_dir.mkdir(parents=True)

    # Uninstalled old version (2023): SHOULD be cleaned!
    old_roaming = roaming / "SmartCAD 2023 Professional x64"
    old_local = local / "SmartCAD2023x64"
    old_progdata = programdata / "SmartCAD2023x64"
    for folder in (old_roaming, old_local, old_progdata):
        folder.mkdir(parents=True)
        (folder / "leftover.txt").write_text("old", encoding="utf-8")

    # Unrelated folder/key: MUST NOT be cleaned!
    unrelated = roaming / "XCrashReport"
    unrelated.mkdir(parents=True)

    cleanup = smartcad.plan_cleanup(
        target_2026,
        products=[installed_2025, target_2026],
        source_profile="dhkma",
        target_profile="alice",
        planned_targets={smartcad._normalise_path(target_2026.data_dir / "alice.CUI")},
        scan_registry=False,
        registry_subkeys=[
            "SmartCAD 2023 Professional x64",
            "SmartCAD 2025 Professional x64",
            "SmartCAD 2026 Professional x64",
            "XCrashReport",
        ],
        target_profile_subkeys=["Default", "dhkma", "alice"],
    )

    assert set(cleanup.directories) == {old_roaming, old_local, old_progdata}
    assert cleanup.skipped_installed == ["SmartCAD 2025 Professional x64"]
    cleaned_file_names = {f.name for f in cleanup.files}
    assert cleaned_file_names == {"dhkma.CUI", "dhkma.xml", "scratch.tmp", "Default.CUI.bak"}
    assert len(cleanup.files) == 5  # includes Backup/Daily/dhkma.CUI
    assert cleanup.registry_keys == [
        r"Software\SOFTLOID\SmartCAD 2023 Professional x64",
        r"Software\SOFTLOID\SmartCAD 2026 Professional x64\Profiles\dhkma",
    ]

    # Execute cleanup through smartcad.execute with mocked registry
    source_prod = make_product(tmp_path)
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=source_prod,
        registry_tree=TREE,
        repo_root=tmp_path,
    )
    restore_plan = smartcad.plan_restore(
        created,
        target_2026,
        repo_root=tmp_path,
        require_installed=False,
        clean_leftovers=False,
    )
    restore_plan.cleanup = cleanup

    deleted_keys: list[str] = []
    monkeypatch.setattr(
        registry,
        "delete_tree",
        lambda key, hive=None: (deleted_keys.append(key), 1)[1],
    )
    monkeypatch.setattr(registry, "write_typed_value", lambda *args, **kwargs: None)
    monkeypatch.setattr(smartcad, "_installed_font_names", lambda: {"malgun gothic"})

    report = smartcad.execute(
        restore_plan,
        registry_enabled=True,
        check_running=False,
        require_installed=False,
        install_fonts=False,
        clean_leftovers=True,
    )
    assert report.ok
    assert report.cleaned_dirs == 3
    assert report.cleaned_files == 5
    assert report.cleaned_keys == 2
    assert not old_roaming.exists()
    assert not old_local.exists()
    assert not old_progdata.exists()
    assert installed_2025.data_dir.is_dir()
    assert unrelated.is_dir()
    assert (target_2026.data_dir / "Backup" / "Daily" / "Default.CUI").is_file()
    assert not (target_2026.data_dir / "Backup" / "Daily" / "dhkma.CUI").exists()
    assert not (target_2026.data_dir / "scratch.tmp").exists()
    assert deleted_keys == [
        r"Software\SOFTLOID\SmartCAD 2023 Professional x64",
        r"Software\SOFTLOID\SmartCAD 2026 Professional x64\Profiles\dhkma",
    ]


def test_english_only_smartcad_adapts_uilang_profiles_and_helpprefix(tmp_path: Path) -> None:
    source_product = make_product(tmp_path)
    tree = {
        "path": REGISTRY_KEY,
        "values": {},
        "keys": {
            "Settings": {
                "path": REGISTRY_KEY + r"\Settings",
                "values": {
                    "UILANG": {"type": "REG_SZ", "data": "KOR"},
                    "UILANGID": {"type": "REG_DWORD", "data": 1042},
                },
                "keys": {},
            },
            "Profiles": {
                "path": REGISTRY_KEY + r"\Profiles",
                "values": {
                    "": {"type": "REG_SZ", "data": "dhkma"},
                    "KOR": {"type": "REG_SZ", "data": "dhkma"},
                },
                "keys": {
                    "dhkma": {
                        "path": REGISTRY_KEY + r"\Profiles\dhkma",
                        "values": {},
                        "keys": {
                            "Config": {
                                "path": REGISTRY_KEY + r"\Profiles\dhkma\Config",
                                "values": {
                                    "UILANG": {"type": "REG_SZ", "data": "KOR"},
                                    "HELPPREFIX": {
                                        "type": "REG_SZ",
                                        "data": (
                                            "C:\\Program Files\\SOFTLOID\\"
                                            "SmartCAD 2026 Professional x64\\lang\\KOR\\Help\\"
                                        ),
                                    },
                                },
                                "keys": {},
                            }
                        },
                    }
                },
            },
        },
    }
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=source_product,
        registry_tree=tree,
        repo_root=tmp_path,
    )

    install_dir = tmp_path / "eng_install"
    (install_dir / "Lang" / "ENG").mkdir(parents=True)
    (install_dir / "SmartCAD.exe").write_bytes(b"")
    target = smartcad.Product(
        name=source_product.name,
        version=2026,
        edition="Professional x64",
        data_dir=tmp_path / "target" / source_product.name,
        registry_key=REGISTRY_KEY,
        install_dir=install_dir,
    )
    plan = smartcad.plan_restore(
        created,
        target,
        repo_root=tmp_path,
        require_installed=False,
        profile_name="alice",
    )
    assert plan.adapted_language == "ENG"
    assert any("adapted automatically to installed 'ENG'" in w for w in plan.warnings)

    flat = {
        (path, name): entry["data"]
        for path, entries in registry.iter_tree(plan.registry_tree)
        for name, entry in entries.items()
    }
    assert flat[(REGISTRY_KEY + r"\Settings", "UILANG")] == "ENG"
    assert flat[(REGISTRY_KEY + r"\Settings", "UILANGID")] == 1033
    assert flat[(REGISTRY_KEY + r"\Profiles", "ENG")] == "alice"
    assert (REGISTRY_KEY + r"\Profiles", "KOR") not in flat
    assert flat[(REGISTRY_KEY + r"\Profiles\alice\Config", "UILANG")] == "ENG"
    assert r"\lang\ENG\Help" in str(flat[(REGISTRY_KEY + r"\Profiles\alice\Config", "HELPPREFIX")])


def test_safety_backup_targets_specified_product(tmp_path: Path) -> None:
    prod_2025 = make_product(tmp_path, "SmartCAD 2025 Professional x64")
    saved = smartcad.safety_backup(tmp_path, product=prod_2025)
    assert saved is not None
    assert saved.product == "SmartCAD 2025 Professional x64"
    assert saved.label == "Before restore"


def test_detect_products_deduplicates_case_insensitively(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    roaming = tmp_path / "SOFTLOID"
    (roaming / "smartcad 2026 professional x64").mkdir(parents=True)
    monkeypatch.setattr(smartcad, "roaming_root", lambda: roaming)
    monkeypatch.setattr(smartcad, "local_root", lambda: tmp_path / "local")
    monkeypatch.setattr(smartcad, "_programdata_product_root", lambda: tmp_path / "progdata")
    monkeypatch.setattr(smartcad, "detect_installations", lambda: [])
    monkeypatch.setattr(
        registry,
        "read_subkeys",
        lambda path, hive=None: ["SmartCAD 2026 Professional x64"],
    )
    products = smartcad.detect_products()
    assert len(products) == 1


def test_detect_installations_continues_after_oserror_on_first_hklm_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[str] = []

    def fake_read_subkeys(root: str, hive=None) -> list[str]:
        calls.append(root)
        if root == smartcad.HKLM_ROOTS[0]:
            raise PermissionError("access denied")
        return ["SmartCAD 2026 Standard x86"]

    monkeypatch.setattr(registry, "HKEY_LOCAL_MACHINE", object())
    monkeypatch.setattr(registry, "read_subkeys", fake_read_subkeys)
    monkeypatch.setattr(
        smartcad,
        "_read_install_registry",
        lambda key_path, hive: ({"InstallDir": str(tmp_path)}, str(tmp_path)),
    )
    monkeypatch.setattr(smartcad, "_program_files_roots", lambda: [])

    installations = smartcad.detect_installations()
    assert calls == list(smartcad.HKLM_ROOTS)
    assert len(installations) == 1
    assert installations[0].name == "SmartCAD 2026 Standard x86"


def test_build_remap_rules_handles_custom_temp_and_user_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = {
        "user_home": r"C:\Users\old",
        "localappdata": r"C:\Users\old\AppData\Local",
        "temp": r"C:\Users\old\AppData\Local\Temp",
    }
    target = {
        "user_home": r"C:\Users\new",
        "localappdata": r"C:\Users\new\AppData\Local",
        "temp": r"D:\CustomTemp",
    }
    target_product = smartcad.Product(
        name="SmartCAD 2026 Professional x64",
        version=2026,
        edition="Professional x64",
        data_dir=Path(r"C:\Users\new\AppData\Roaming\SOFTLOID\SmartCAD 2026 Professional x64"),
        registry_key=REGISTRY_KEY,
    )
    rules = smartcad.build_remap_rules(source, target, [], target_product)
    assert smartcad.remap_text(r"C:\Users\old\AppData\Local\Temp\cad.tmp", rules) == (
        r"D:\CustomTemp\cad.tmp"
    )

    monkeypatch.delenv("USERNAME", raising=False)
    monkeypatch.delenv("USER", raising=False)
    assert smartcad._current_user(Path(r"C:\Users\fallback_user")) == "fallback_user"


def test_execute_handles_readonly_files_in_cleanup_copy_and_rewrite(tmp_path: Path) -> None:
    import os
    import stat

    source_product = make_product(tmp_path)
    (source_product.data_dir / "config.ini").write_text(
        f"path={source_product.data_dir}\\Templates\n", encoding="utf-8"
    )
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=source_product,
        registry_tree=TREE,
        repo_root=tmp_path,
    )
    # Mark backed-up source file as read-only
    backup_ini = created.path / smartcad.FILES_DIR / "config.ini"
    os.chmod(backup_ini, stat.S_IREAD)

    roaming = tmp_path / "target_roaming" / "SOFTLOID"
    target_dir = roaming / "SmartCAD 2026 Professional x64"
    target_dir.mkdir(parents=True)
    existing_ini = target_dir / "config.ini"
    existing_ini.write_text("old-readonly", encoding="utf-8")
    os.chmod(existing_ini, stat.S_IREAD)

    stale_file = target_dir / "stale.bak"
    stale_file.write_text("stale", encoding="utf-8")
    os.chmod(stale_file, stat.S_IREAD)

    old_dir = roaming / "SmartCAD 2022 Professional x64"
    old_dir.mkdir()
    old_ro_file = old_dir / "locked.ctb"
    old_ro_file.write_text("ctb", encoding="utf-8")
    os.chmod(old_ro_file, stat.S_IREAD)

    target = smartcad.Product(
        name="SmartCAD 2026 Professional x64",
        version=2026,
        edition="Professional x64",
        data_dir=target_dir,
        registry_key=REGISTRY_KEY,
    )
    plan = smartcad.plan_restore(created, target, repo_root=tmp_path, require_installed=False)
    try:
        report = smartcad.execute(
            plan,
            registry_enabled=False,
            check_running=False,
            require_installed=False,
            install_fonts=False,
            clean_leftovers=True,
        )
        assert report.ok
        assert not old_dir.exists()
        assert not stale_file.exists()
        assert str(target_dir) in existing_ini.read_text(encoding="utf-8")
    finally:
        # Ensure pytest tmp cleanup can remove the read-only backup file
        os.chmod(backup_ini, stat.S_IWRITE | stat.S_IREAD)


def test_verify_paths_checks_srchpathext_and_pdfimagepath_sl(tmp_path: Path) -> None:
    missing_a = tmp_path / "missing_ext"
    missing_b = tmp_path / "missing_pdf"
    product = make_product(tmp_path)
    tree = {
        "path": REGISTRY_KEY,
        "values": {},
        "keys": {
            "Profiles": {
                "path": REGISTRY_KEY + r"\Profiles",
                "values": {},
                "keys": {
                    "Default": {
                        "path": REGISTRY_KEY + r"\Profiles\Default",
                        "values": {
                            "SRCHPATHEXT": {"type": "REG_SZ", "data": str(missing_a)},
                            "PDFIMAGEPATH_SL": {"type": "REG_SZ", "data": str(missing_b)},
                        },
                        "keys": {},
                    }
                },
            }
        },
    }
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=product,
        registry_tree=tree,
        repo_root=tmp_path,
    )
    plan = smartcad.plan_restore(created, product, repo_root=tmp_path, require_installed=False)
    issues = smartcad.verify_paths(plan)
    assert {item.name for item in issues} == {"SRCHPATHEXT", "PDFIMAGEPATH_SL"}


def test_cleanup_removes_stale_profile_language_values_and_rejects_reserved_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert smartcad._sanitize_profile_name("CON") == ""
    assert smartcad._sanitize_profile_name("nul.txt") == ""
    assert smartcad._sanitize_profile_name("COM1") == ""
    assert smartcad._sanitize_profile_name("alice") == "alice"

    target = smartcad.Product(
        name="SmartCAD 2026 Professional x64",
        version=2026,
        edition="Professional x64",
        data_dir=tmp_path / "SmartCAD 2026 Professional x64",
        registry_key=REGISTRY_KEY,
    )
    cleanup = smartcad.plan_cleanup(
        target,
        products=[target],
        source_profile="dhkma",
        target_profile="alice",
        scan_registry=False,
        target_profile_values={"": "dhkma", "KOR": "dhkma", "ENG": "dhkma"},
        original_language="KOR",
        adapted_language="ENG",
    )
    profiles_key = REGISTRY_KEY + r"\Profiles"
    assert cleanup.registry_values == [(profiles_key, "KOR")]
    assert cleanup.preview_items()

    # Without language adaptation, ghost ENG=dhkma value pointing to deleted dhkma is cleaned.
    cleanup_ghost = smartcad.plan_cleanup(
        target,
        products=[target],
        source_profile="dhkma",
        target_profile="alice",
        scan_registry=False,
        target_profile_values={"": "dhkma", "KOR": "dhkma", "ENG": "dhkma"},
        original_language="KOR",
        adapted_language="",
    )
    assert cleanup_ghost.registry_values == [(profiles_key, "ENG")]

    deleted_values: list[tuple[str, str]] = []
    monkeypatch.setattr(
        registry,
        "delete_value",
        lambda key, val, hive=None: (deleted_values.append((key, val)), True)[1],
    )
    monkeypatch.setattr(registry, "write_typed_value", lambda *args, **kwargs: None)
    monkeypatch.setattr(smartcad, "_installed_font_names", lambda: {"malgun gothic"})
    source_prod = make_product(tmp_path)
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=source_prod,
        registry_tree=TREE,
        repo_root=tmp_path,
    )
    restore_plan = smartcad.plan_restore(
        created, target, repo_root=tmp_path, require_installed=False, clean_leftovers=False
    )
    restore_plan.cleanup = cleanup_ghost
    report = smartcad.execute(
        restore_plan,
        registry_enabled=True,
        check_running=False,
        require_installed=False,
        install_fonts=False,
        clean_leftovers=True,
    )
    assert report.ok
    assert report.cleaned_values == 1
    assert deleted_values == [(profiles_key, "ENG")]


def test_programdata_product_dir_autodetects_flat_roaming_and_registry_layouts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    softloid = tmp_path / "ProgramData" / "SOFTLOID"
    user_root = softloid / "ugjea"
    monkeypatch.setattr(smartcad, "_programdata_product_root", lambda: user_root)

    # 1. Flat layout under ProgramData\SOFTLOID\SmartCAD2025x64 (no per-user folder)
    flat_dir = softloid / "SmartCAD2025x64"
    (flat_dir / "Print Styles").mkdir(parents=True)
    detected = smartcad._programdata_product_dir(
        2025, "Professional x64", name="SmartCAD 2025 Professional x64"
    )
    assert detected == flat_dir

    # 2. Existing HKCU registry PRINTSTYLEPATH overrides disk scan when valid
    custom_root = tmp_path / "CustomPD" / "SC25"
    (custom_root / "Print Styles").mkdir(parents=True)
    reg_key = r"Software\SOFTLOID\SmartCAD 2025 Professional x64"
    monkeypatch.setattr(
        registry,
        "read_subkeys",
        lambda path, hive=None: ["Default"] if path.endswith(r"\Profiles") else [],
    )
    monkeypatch.setattr(
        registry,
        "read_values",
        lambda path, hive=None: (
            {"PRINTSTYLEPATH": str(custom_root / "Print Styles") + "\\"}
            if path.endswith(r"\Config")
            else {"": "Default"}
        ),
    )
    detected_reg = smartcad._programdata_product_dir(
        2025,
        "Professional x64",
        name="SmartCAD 2025 Professional x64",
        registry_key=reg_key,
    )
    assert detected_reg == custom_root

    # 3. Roaming data_dir fallback when Print Styles lives inside %APPDATA%
    roaming_dir = tmp_path / "Roaming" / "SOFTLOID" / "SmartCAD 2024 Professional x64"
    (roaming_dir / "Print Styles").mkdir(parents=True)
    detected_roaming = smartcad._programdata_product_dir(
        2024,
        "Professional x64",
        name="SmartCAD 2024 Professional x64",
        data_dir=roaming_dir,
    )
    assert detected_roaming == roaming_dir


def test_plan_restore_remaps_subfolders_and_creates_runtime_subdirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_pd = r"C:\ProgramData\SOFTLOID\dhkima\SmartCAD2026x64"
    source_product = make_product(tmp_path, "SmartCAD 2026 Professional x64")
    source_product = smartcad.Product(
        name=source_product.name,
        version=source_product.version,
        edition=source_product.edition,
        data_dir=source_product.data_dir,
        registry_key=source_product.registry_key,
        programdata_dir=Path(source_pd),
        install_dir=Path(r"C:\Program Files\SOFTLOID\SmartCAD 2026 Professional x64"),
    )
    tree = {
        "path": source_product.registry_key,
        "values": {},
        "keys": {
            "Profiles": {
                "path": source_product.registry_key + r"\Profiles",
                "values": {"": {"type": "REG_SZ", "data": "Default"}},
                "keys": {
                    "Default": {
                        "path": source_product.registry_key + r"\Profiles\Default",
                        "values": {},
                        "keys": {
                            "Config": {
                                "path": source_product.registry_key + r"\Profiles\Default\Config",
                                "values": {
                                    "PRINTSTYLEPATH": {
                                        "type": "REG_SZ",
                                        "data": source_pd + "\\Print Styles\\",
                                    },
                                    "PRINTERCONFIGDIR": {
                                        "type": "REG_SZ",
                                        "data": source_pd + "\\Printers\\",
                                    },
                                    "TEXLIBPATH": {
                                        "type": "REG_SZ",
                                        "data": source_pd + "\\Textures\\",
                                    },
                                    "SAVEFILEPATH": {
                                        "type": "REG_SZ",
                                        "data": source_pd + "\\AutoSaveDrawing\\",
                                    },
                                    "PDFIMAGEPATH_SL": {
                                        "type": "REG_SZ",
                                        "data": source_pd + "\\PDFImportImagePath\\",
                                    },
                                    "DRAWINGPATH": {
                                        "type": "REG_SZ",
                                        "data": "C:\\ProgramData\\SOFTLOID\\dhkima\\",
                                    },
                                    "SRCHPATH": {
                                        "type": "REG_SZ",
                                        "data": ";".join(
                                            [
                                                source_pd + "\\Print Styles\\",
                                                source_pd + "\\Printers\\",
                                                source_pd + "\\Textures\\",
                                                source_pd + "\\AutoSaveDrawing\\",
                                                source_pd + "\\PDFImportImagePath\\",
                                            ]
                                        ),
                                    },
                                },
                                "keys": {},
                            }
                        },
                    }
                },
            }
        },
    }
    monkeypatch.setattr(
        smartcad,
        "system_environment",
        lambda repo_root=None: smartcad.Environment(
            hostname="SRC",
            user="dhkima",
            user_home=Path(r"C:\Users\dhkima"),
            appdata=Path(r"C:\Users\dhkima\AppData\Roaming"),
            localappdata=Path(r"C:\Users\dhkima\AppData\Local"),
            programdata=Path(r"C:\ProgramData"),
            repo_root=tmp_path,
        ),
    )
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=source_product,
        registry_tree=tree,
        repo_root=tmp_path,
    )

    # Target PC: SmartCAD 2025 with flat ProgramData\SOFTLOID\SmartCAD2025x64 (no <user>)
    # and Textures living inside install_dir\Textures.
    target_pd_root = tmp_path / "TargetProgramData"
    target_pd = target_pd_root / "SOFTLOID" / "SmartCAD2025x64"
    (target_pd / "Print Styles").mkdir(parents=True)
    (target_pd / "Printers").mkdir(parents=True)
    target_install = tmp_path / "Install2025"
    (target_install / "Textures").mkdir(parents=True)
    (target_install / "SmartCAD.exe").write_bytes(b"")
    target_roaming = tmp_path / "Users" / "ugjea" / "AppData" / "Roaming" / "SOFTLOID"
    target_data = target_roaming / "SmartCAD 2025 Professional x64"
    target_data.mkdir(parents=True)

    target_product = smartcad.Product(
        name="SmartCAD 2025 Professional x64",
        version=2025,
        edition="Professional x64",
        data_dir=target_data,
        registry_key=r"Software\SOFTLOID\SmartCAD 2025 Professional x64",
        local_dir=tmp_path
        / "Users"
        / "ugjea"
        / "AppData"
        / "Local"
        / "SOFTLOID"
        / "SmartCAD2025x64",
        programdata_dir=target_pd,
        install_dir=target_install,
    )
    monkeypatch.setattr(
        smartcad,
        "system_environment",
        lambda repo_root=None: smartcad.Environment(
            hostname="DST",
            user="ugjea",
            user_home=tmp_path / "Users" / "ugjea",
            appdata=tmp_path / "Users" / "ugjea" / "AppData" / "Roaming",
            localappdata=tmp_path / "Users" / "ugjea" / "AppData" / "Local",
            programdata=target_pd_root,
            repo_root=tmp_path,
        ),
    )

    plan = smartcad.plan_restore(
        created, target_product, repo_root=tmp_path, require_installed=False, install_fonts=False
    )
    remapper = smartcad.Remapper(plan.rules)
    assert remapper.remap(source_pd + "\\Textures\\") == str(target_install / "Textures") + "\\"
    assert remapper.remap("C:\\ProgramData\\SOFTLOID\\dhkima\\") == str(target_pd) + "\\"

    report = smartcad.execute(
        plan,
        registry_enabled=False,
        check_running=False,
        require_installed=False,
        install_fonts=False,
    )
    assert report.ok
    assert (target_pd / "AutoSaveDrawing").is_dir()
    assert (target_pd / "PDFImportImagePath").is_dir()
    assert smartcad.verify_paths(plan) == []


def test_execute_skips_admin_protected_programdata_leftover_without_failing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_prod = make_product(tmp_path)
    created = smartcad.create(
        tmp_path / "SmartCAD" / "backups",
        product=source_prod,
        registry_tree=TREE,
        repo_root=tmp_path,
    )

    roaming = tmp_path / "roaming" / "SOFTLOID"
    local = tmp_path / "local" / "SOFTLOID"
    pd_user = tmp_path / "ProgramData" / "SOFTLOID" / "alice"
    target = smartcad.Product(
        name="SmartCAD 2027 Professional x64",
        version=2027,
        edition="Professional x64",
        data_dir=roaming / "SmartCAD 2027 Professional x64",
        registry_key=r"Software\SOFTLOID\SmartCAD 2027 Professional x64",
        local_dir=local / "SmartCAD2027x64",
        programdata_dir=pd_user / "SmartCAD2027x64",
    )
    target.data_dir.mkdir(parents=True)
    target.local_dir.mkdir(parents=True)
    (target.programdata_dir / "Print Styles").mkdir(parents=True)

    old_roaming = roaming / "SmartCAD 2026 Professional x64"
    old_pd = pd_user / "SmartCAD2026x64"
    old_roaming.mkdir(parents=True)
    (old_pd / "Print Styles").mkdir(parents=True)

    plan = smartcad.plan_restore(
        created,
        target,
        repo_root=tmp_path,
        require_installed=False,
        install_fonts=False,
        clean_leftovers=True,
    )
    assert old_roaming in plan.cleanup.directories
    assert old_pd in plan.cleanup.directories

    real_rmtree = smartcad.shutil.rmtree

    def fake_rmtree(path, *args, **kwargs):
        if Path(path) == old_pd:
            raise PermissionError(13, "Access is denied", str(old_pd / "Print Styles" / "a.lnk"))
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(smartcad.shutil, "rmtree", fake_rmtree)

    logs: list[str] = []
    report = smartcad.execute(
        plan,
        on_log=logs.append,
        registry_enabled=False,
        check_running=False,
        require_installed=False,
        install_fonts=False,
        clean_leftovers=True,
    )
    assert report.ok
    assert report.failures == []
    assert report.cleaned_dirs == 1
    assert report.admin_cleanup_skipped == [old_pd]
    assert not old_roaming.exists()
    assert old_pd.exists()
    assert "1 admin-protected folder(s) skipped" in report.summary()
    assert any("admin-protected leftover folder" in line for line in logs)

    # PermissionError in user-owned Roaming folder is still reported as a failure.
    old_roaming.mkdir(parents=True)

    def fail_roaming(path, *args, **kwargs):
        if Path(path) == old_roaming:
            raise PermissionError(13, "Locked", str(old_roaming))
        return fake_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(smartcad.shutil, "rmtree", fail_roaming)
    report2 = smartcad.execute(
        plan,
        registry_enabled=False,
        check_running=False,
        require_installed=False,
        install_fonts=False,
        clean_leftovers=True,
    )
    assert not report2.ok
    assert any(str(old_roaming) in f for f in report2.failures)
    assert report2.admin_cleanup_skipped == [old_pd]


def test_admin_cleanup_command_and_safe_elevated_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from Solidworks import organize

    folder = tmp_path / "ProgramData" / "SOFTLOID" / "o'brien" / "SmartCAD2026x64"
    folder.mkdir(parents=True)
    cmd = smartcad.admin_cleanup_command([folder])
    assert "o''brien" in cmd
    assert "Remove-Item -LiteralPath" in cmd

    # Active installed SmartCAD folder and non-SOFTLOID folder must be rejected.
    install_2027 = tmp_path / "install_2027"
    install_2027.mkdir()
    (install_2027 / "SmartCAD.exe").write_bytes(b"")
    active_pd = tmp_path / "ProgramData" / "SOFTLOID" / "o'brien" / "SmartCAD2027x64"
    active_pd.mkdir(parents=True)
    unsafe_dir = tmp_path / "Windows" / "System32"
    unsafe_dir.mkdir(parents=True)
    active_prod = smartcad.Product(
        name="SmartCAD 2027 Professional x64",
        version=2027,
        edition="Professional x64",
        data_dir=tmp_path / "roaming" / "SmartCAD 2027 Professional x64",
        registry_key=r"Software\SOFTLOID\SmartCAD 2027 Professional x64",
        programdata_dir=active_pd,
        install_dir=install_2027,
    )

    scripts: list[str] = []

    def fake_run_elevated(script: str, log_path: Path) -> tuple[bool, str]:
        scripts.append(script)
        smartcad.shutil.rmtree(folder)
        return True, f"start\nOK: folder {folder}\ndone\n"

    monkeypatch.setattr(organize, "run_elevated", fake_run_elevated)

    removed, errors = smartcad.clean_admin_directories(
        [folder, active_pd, unsafe_dir],
        products=[active_prod],
    )
    assert removed == [folder]
    assert not folder.exists()
    assert active_pd.exists()
    assert unsafe_dir.exists()
    assert len(errors) == 2
    assert len(scripts) == 1
    assert "Remove-DirTree" in scripts[0]
